import os
from datetime import date, datetime, timezone
from xml.etree import ElementTree as ET

import requests


TOKEN = os.environ.get("ACCESS_TOKEN") or os.environ.get("GITHUB_TOKEN")
USERNAME = os.environ.get("USER_NAME", "eriecua")
BASE = "https://api.github.com"
HEADERS = {"Accept": "application/vnd.github+json"}
if TOKEN:
    HEADERS["Authorization"] = f"Bearer {TOKEN}"


def graphql(query, variables=None):
    response = requests.post(
        f"{BASE}/graphql",
        headers=HEADERS,
        json={"query": query, "variables": variables or {}},
        timeout=30,
    )
    response.raise_for_status()
    payload = response.json()
    if payload.get("errors"):
        raise RuntimeError(payload["errors"])
    return payload["data"]


def rest(path):
    response = requests.get(f"{BASE}{path}", headers=HEADERS, timeout=30)
    response.raise_for_status()
    if response.status_code == 202 or not response.content:
        return []
    return response.json()


def format_number(value):
    return f"{value:,}"


def calculate_age(birthday):
    today = date.today()
    years = today.year - birthday.year
    if (today.month, today.day) < (birthday.month, birthday.day):
        years -= 1
    return years


def get_profile_metrics():
    now = datetime.now(timezone.utc)
    year_start = now.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
    query = """
    query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        followers { totalCount }
        repositories(first: 100, ownerAffiliations: OWNER) {
          totalCount
          nodes {
            name
            stargazerCount
          }
        }
        repositoriesContributedTo(
          first: 100
          contributionTypes: [COMMIT, PULL_REQUEST, ISSUE]
        ) {
          totalCount
        }
        contributionsCollection(from: $from, to: $to) {
          totalCommitContributions
          restrictedContributionsCount
        }
      }
    }
    """
    user = graphql(
        query,
        {
            "login": USERNAME,
            "from": year_start.isoformat(),
            "to": now.isoformat(),
        },
    )["user"]
    stars = sum(repo["stargazerCount"] for repo in user["repositories"]["nodes"])
    return {
        "repos": user["repositories"]["totalCount"],
        "stars": stars,
        "followers": user["followers"]["totalCount"],
        "contributions": user["repositoriesContributedTo"]["totalCount"],
        "commits": (
            user["contributionsCollection"]["totalCommitContributions"]
            + user["contributionsCollection"]["restrictedContributionsCount"]
        ),
    }


def get_owned_repos():
    repos = []
    page = 1
    while True:
        batch = rest(
            f"/users/{USERNAME}/repos"
            f"?per_page=100&page={page}&sort=updated&type=owner"
        )
        if not batch:
            break
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    return repos


def get_loc():
    added = deleted = 0
    for repo in get_owned_repos():
        owner = repo["owner"]["login"]
        name = repo["name"]
        contributors = rest(f"/repos/{owner}/{name}/stats/contributors")
        if not isinstance(contributors, list):
            continue
        for contributor in contributors:
            author = contributor.get("author")
            if author and author.get("login", "").lower() == USERNAME.lower():
                for week in contributor.get("weeks", []):
                    added += week.get("a", 0)
                    deleted += week.get("d", 0)
                break
    return {"add": added, "delete": deleted, "net": added - deleted}


def set_text(root, element_id, text):
    element = root.find(f".//*[@id='{element_id}']")
    if element is not None:
        element.text = str(text)


def update_svg(filename, metrics):
    tree = ET.parse(filename)
    root = tree.getroot()
    age = calculate_age(date(2001, 9, 8))
    values = {
        "age_data": f"{age} years",
        "commit_data": format_number(metrics["commits"]),
        "star_data": format_number(metrics["stars"]),
        "repo_data": format_number(metrics["repos"]),
        "contrib_data": format_number(metrics["contributions"]),
        "follower_data": format_number(metrics["followers"]),
        "loc_data": format_number(metrics["loc"]["net"]),
        "loc_add": format_number(metrics["loc"]["add"]),
        "loc_del": format_number(metrics["loc"]["delete"]),
    }
    for element_id, text in values.items():
        set_text(root, element_id, text)
        dots = root.find(f".//*[@id='{element_id}_dots']")
        if dots is not None:
            dots.text = " " + "." * max(2, 20 - len(text)) + " "
    tree.write(filename, encoding="unicode", xml_declaration=True)


def main():
    metrics = get_profile_metrics()
    metrics["loc"] = get_loc()
    for filename in ("light_mode.svg", "dark_mode.svg"):
        update_svg(filename, metrics)


if __name__ == "__main__":
    main()
