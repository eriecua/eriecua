"""Actualiza el README de perfil estilo neofetch de Erick (eriecua).

Hace dos cosas, una vez al día desde GitHub Actions:
1. Descarga su foto de perfil de GitHub y la convierte a arte ASCII
   (solo símbolos). Si cambia su foto, el dibujo se actualiza solo.
2. Consulta la API de GitHub y actualiza repos, commits y líneas de
   código en el panel derecho de dark_mode.svg y light_mode.svg.

Con el secreto ACCESS_TOKEN (token clásico con permiso `repo`) suma
también los repos privados y las líneas de código. Sin token usa la
API pública: repos públicos y commits de la rama principal de cada
repo público, así la fila Commits aparece igual.
"""
import datetime
import html
import io
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

from PIL import Image, ImageOps

USER = os.environ.get("USER_NAME", "eriecua")
TOKEN = os.environ.get("ACCESS_TOKEN", "")
SYMBOLS = "@%$#&*+=-:. "  # de más oscuro a más claro, solo símbolos
WIDTH, HEIGHT = 38, 25    # 38 símbolos: termina antes del panel (x=390)


def avatar_ascii():
    """Foto de perfil de GitHub -> 25 líneas ASCII de 38 símbolos."""
    url = f"https://github.com/{USER}.png?size=460"
    data = urllib.request.urlopen(url).read()
    img = Image.open(io.BytesIO(data)).convert("L")
    img = ImageOps.autocontrast(img)
    # Recorte a cabeza y hombros para que el rostro se reconozca.
    w, h = img.size
    img = img.crop((int(w * 0.22), 0, int(w * 0.78), int(h * 0.64)))
    # Los caracteres son más altos que anchos: se aplasta la imagen
    # antes de convertir, igual que hizo Andrew, para que no se estire.
    img = img.resize((WIDTH, HEIGHT))
    lines = []
    for y in range(HEIGHT):
        line = "".join(
            SYMBOLS[min(len(SYMBOLS) - 1, img.getpixel((x, y)) * len(SYMBOLS) // 256)]
            for x in range(WIDTH)
        )
        lines.append(line.rstrip().ljust(WIDTH))
    return lines


def graphql(query, variables):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": f"token {TOKEN}", "Content-Type": "application/json"},
    )
    return json.loads(urllib.request.urlopen(req).read())["data"]


def github_stats():
    """Repos propios, commits y líneas de código (altas menos bajas)
    de la rama principal de cada repo propio."""
    query = """
    query($login: String!) {
      user(login: $login) {
        repositories(ownerAffiliations: OWNER, first: 100) {
          totalCount
          nodes {
            name
            defaultBranchRef {
              target { ... on Commit {
                history(first: 100) {
                  totalCount
                  pageInfo { hasNextPage endCursor }
                  nodes { additions deletions }
                }
              } }
            }
          }
        }
      }
    }"""
    repos = graphql(query, {"login": USER})["user"]["repositories"]
    commits = loc = 0
    for repo in repos["nodes"]:
        ref = repo["defaultBranchRef"]
        if not ref:
            continue
        history = ref["target"]["history"]
        commits += history["totalCount"]
        loc += sum(n["additions"] - n["deletions"] for n in history["nodes"])
        # Repos con más de 100 commits: se sigue paginando su historial.
        cursor = history["pageInfo"]["endCursor"]
        while history["pageInfo"]["hasNextPage"]:
            page = """
            query($login: String!, $name: String!, $cursor: String!) {
              repository(owner: $login, name: $name) {
                defaultBranchRef { target { ... on Commit {
                  history(first: 100, after: $cursor) {
                    pageInfo { hasNextPage endCursor }
                    nodes { additions deletions }
                  } } } }
              }
            }"""
            data = graphql(page, {"login": USER, "name": repo["name"], "cursor": cursor})
            history = data["repository"]["defaultBranchRef"]["target"]["history"]
            loc += sum(n["additions"] - n["deletions"] for n in history["nodes"])
            cursor = history["pageInfo"]["endCursor"]
    return {"repos": repos["totalCount"], "commits": commits, "loc": loc}


def rest_get(url):
    headers = {"Accept": "application/vnd.github+json",
               "User-Agent": f"{USER}-profile-readme"}
    if TOKEN:
        headers["Authorization"] = f"token {TOKEN}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req) as resp:
        return resp.headers, json.loads(resp.read())


def commits_in_link_header(link, page_len):
    """Total de commits según el encabezado Link de la API REST.

    Pidiendo per_page=1, la página `rel="last"` es el total. Sin Link
    hay una sola página: el total es lo que vino en ella (0 o 1).
    """
    match = re.search(r'[?&]page=(\d+)>;\s*rel="last"', link or "")
    return int(match.group(1)) if match else page_len


def public_stats():
    """Repos públicos y commits de su rama principal, sin token.

    Es el mismo criterio que github_stats() pero solo con lo público:
    suma el historial completo de la rama principal de cada repo.
    """
    repos, page = [], 1
    while True:
        _, batch = rest_get(
            f"https://api.github.com/users/{USER}/repos"
            f"?type=owner&per_page=100&page={page}")
        repos += batch
        if len(batch) < 100:
            break
        page += 1
    commits = 0
    for repo in repos:
        branch = urllib.parse.quote(repo["default_branch"], safe="")
        url = (f"https://api.github.com/repos/{USER}/{repo['name']}"
               f"/commits?sha={branch}&per_page=1")
        try:
            headers, batch = rest_get(url)
        except urllib.error.HTTPError as err:
            if err.code == 409:  # repo vacío, sin commits todavía
                continue
            raise
        commits += commits_in_link_header(headers.get("Link", ""), len(batch))
    return {"repos": len(repos), "commits": commits}


ACCOUNT_CREATED = datetime.date(2026, 6, 24)  # creación de la cuenta eriecua


def uptime_text(today=None):
    """Tiempo desde que Erick creó su cuenta de GitHub, estilo Andrew."""
    today = today or datetime.date.today()
    months = (today.year - ACCOUNT_CREATED.year) * 12 + today.month - ACCOUNT_CREATED.month
    def anchor(m):
        return datetime.date(ACCOUNT_CREATED.year + (ACCOUNT_CREATED.month - 1 + m) // 12,
                             (ACCOUNT_CREATED.month - 1 + m) % 12 + 1, ACCOUNT_CREATED.day)
    if anchor(months) > today:
        months -= 1
    days = (today - anchor(months)).days
    years, months = divmod(months, 12)
    parts = []
    if years:
        parts.append(f"{years} año" + ("s" if years != 1 else ""))
    if months or not years:
        parts.append(f"{months} mes" + ("es" if months != 1 else ""))
    parts.append(f"{days} día" + ("s" if days != 1 else ""))
    return ", ".join(parts)


def stat_line(svg, key, value):
    """Línea clave:valor de 60 caracteres con los colores del SVG."""
    pal = {"key": "#ffa657", "value": "#a5d6ff", "cc": "#616e7f"}
    if 'fill="#953800"' in svg:
        pal = {"key": "#953800", "value": "#0a3069", "cc": "#6e7781"}
    dots = 60 - 2 - len(key) - 2 - 1 - len(value)
    return (f'<tspan class="cc" fill="{pal["cc"]}">. </tspan>'
            f'<tspan class="key" fill="{pal["key"]}">{key}</tspan>:'
            f'<tspan class="cc" fill="{pal["cc"]}"> {"." * dots} </tspan>'
            f'<tspan class="value" fill="{pal["value"]}">{value}</tspan>')


def update_svg(path, ascii_lines, stats):
    svg = open(path, encoding="utf-8").read().replace("<ns0:", "<").replace("</ns0:", "</").replace("xmlns:ns0=", "xmlns=")
    # Reemplaza las 25 filas del bloque ASCII (x=15).
    rows = iter(ascii_lines)
    svg = re.sub(
        r'(<tspan x="15" y="\d+">).*?(</tspan>)',
        lambda m: m.group(1) + html.escape(next(rows)) + m.group(2),
        svg, count=HEIGHT,
    )
    # Uptime y repos: reemplaza el valor y reajusta los puntos guía
    # para que la línea siga midiendo 60 caracteres, alineada a la derecha.
    keys = {"uptime": "Uptime.GitHub", "repos": "Repos"}
    values = {"uptime": uptime_text()}
    if stats.get("repos"):
        values["repos"] = f"{stats['repos']:,}"
    for stat, text in values.items():
        dots = 60 - 2 - len(keys[stat]) - 2 - 1 - len(text)
        svg = re.sub(
            rf'(<tspan class="cc" id="dots_{stat}"[^>]*>).*?(</tspan>)',
            lambda m: m.group(1) + " " + "." * dots + " " + m.group(2), svg)
        svg = re.sub(
            rf'(<tspan class="value" id="stat_{stat}"[^>]*>).*?(</tspan>)',
            lambda m: m.group(1) + text + m.group(2), svg)
    # Commits y líneas de código: solo se muestran si el valor es
    # mayor a cero; si no, la fila queda vacía (nada de ceros). Si la
    # corrida no trajo el dato (p. ej. sin token no hay líneas), se
    # deja la fila como estaba en vez de borrarla.
    for stat, key in (("commits", "Commits"), ("loc", "Líneas de código")):
        if stat not in stats:
            continue
        value = stats[stat]
        inner = stat_line(svg, key, f"{value:,}") if value > 0 else ""
        svg = re.sub(
            rf'(<tspan x="390" y="\d+" id="row_{stat}">).*?(</tspan>\n)',
            lambda m: m.group(1) + inner + m.group(2), svg, flags=re.S)
    open(path, "w", encoding="utf-8").write(svg)


def stats_fallback():
    try:
       return github_stats()
    except Exception as err:
        print("GraphQL falló, usando API pública autenticada:", err)
        return public_stats()


if __name__ == "__main__":
    lines = avatar_ascii()
    if TOKEN:
        stats = stats_fallback()
    else:
        # Sin token igual se llenan repos y commits con la API
        # pública; si GitHub limita la IP, se conserva lo que haya.
        try:
            stats = public_stats()
        except Exception as err:
            print("Sin ACCESS_TOKEN y la API pública falló:", err)
            stats = {}
    for name in ("dark_mode.svg", "light_mode.svg"):
        update_svg(name, lines, stats)
    print("Perfil actualizado:", stats or "solo ASCII")





