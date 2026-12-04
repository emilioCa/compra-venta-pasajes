import re

from tests.conftest import codigo_error

RAIZ = "http://testserver"


def test_la_raiz_lleva_a_la_interfaz_y_sus_archivos_cargan(api):
    pagina = api.http.get(f"{RAIZ}/")
    assert pagina.status_code == 200
    assert pagina.url.path == "/ui/"
    archivos = re.findall(r'(?:src|href)="([\w.]+\.(?:js|css))"', pagina.text)
    assert sorted(archivos) == ["app.js", "estilos.css"]
    tipos = {a: api.http.get(f"{RAIZ}/ui/{a}").headers["content-type"] for a in archivos}
    assert tipos["app.js"].startswith("text/javascript")
    assert tipos["estilos.css"].startswith("text/css")


def test_la_interfaz_no_altera_los_errores_de_la_api(api):
    r = api.http.get("/no-existe")
    assert r.status_code == 404
    assert codigo_error(r) == "HTTP_404"
    assert "/" not in api.http.get(f"{RAIZ}/openapi.json").json()["paths"]
