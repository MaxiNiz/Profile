import os
import tempfile

os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")

from html import unescape  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from vota import security  # noqa: E402
from vota.data import decide, questions  # noqa: E402
from vota.main import app  # noqa: E402

HX = {"HX-Request": "true"}


@pytest.fixture
def client():
    security.create_limiter.hits.clear()
    security.play_limiter.hits.clear()
    with TestClient(app) as c:
        yield c


def find_q(html):
    text = unescape(html)
    return next(q for q in questions.QUESTIONS if q["text"] in text)


def answer_all(c, right=True, n=None):
    """Responde la partida en curso usando el banco para saber la correcta."""
    last = None
    for _ in range(n or 50):
        html = c.post("/quiz/next", headers=HX).text
        if "Tu resultado" in html:
            return html
        q = find_q(html)
        opt = q["answer"] if right else (q["answer"] + 1) % len(q["options"])
        c.post("/quiz/answer", data={"option": opt}, headers=HX)
        last = html
    return last


def test_pages_ok(client):
    for url in ["/", "/trivia", "/desafio", "/quien-decide", "/glosario", "/elecciones-2027", "/pregunta-del-dia",
                "/liga"]:
        r = client.get(url)
        assert r.status_code == 200, url
    assert "qué hizo cada gobierno" in client.get("/").text


def test_every_question_valid():
    ids = [q["id"] for q in questions.QUESTIONS]
    assert len(ids) == len(set(ids))
    for q in questions.QUESTIONS:
        assert q["category"] in questions.CATEGORIES
        assert 0 <= q["answer"] < len(q["options"])
        assert q["explanation"] and q["source"]


def test_solo_trivia_by_category(client):
    html = client.post("/trivia/start", data={"category": "elecciones"}, headers=HX).text
    assert "Elecciones 2027" in html
    q = find_q(html)
    assert q["category"] == "elecciones"


def test_solo_all_correct(client):
    client.post("/trivia/start", data={"category": "todas"}, headers=HX)
    # la primera pregunta ya está en pantalla: la respondemos
    result = answer_all(client, right=True)
    assert "8/8" in result
    assert "wa.me" in result


def test_cannot_score_twice(client):
    html = client.post("/trivia/start", data={"category": "todas"}, headers=HX).text
    q = find_q(html)
    client.post("/quiz/answer", data={"option": q["answer"]}, headers=HX)
    client.post("/quiz/answer", data={"option": q["answer"]}, headers=HX)
    client.post("/quiz/next", headers=HX)
    result = answer_all(client, right=False)
    assert "1/8" in result


def test_invalid_option_and_toast_text(client):
    client.post("/trivia/start", data={"category": "todas"}, headers=HX)
    r = client.post("/quiz/answer", data={"option": 99}, headers=HX)
    assert r.status_code == 400
    assert r.text == "Opción inválida"


def test_challenge_flow_and_ranking(client):
    r = client.post("/desafio/crear", data={"alias": "Maxi"}, follow_redirects=False)
    assert r.status_code == 303
    url = r.headers["location"]
    code = url.split("/")[-1]
    assert "Maxi te desafía" in client.get(url).text

    # Juegan dos personas con las mismas preguntas
    with TestClient(app) as friend:
        friend.post(f"/d/{code}/start", data={"alias": "Amigo"}, headers=HX)
        res_friend = answer_all(friend, right=False)
        assert "Ranking del desafío" in res_friend

    client.post(f"/d/{code}/start", data={"alias": "Maxi"}, headers=HX)
    res = answer_all(client, right=True)
    assert "10/10" in res
    assert res.index(">Maxi<") < res.index(">Amigo<")  # Maxi primero en el ranking

    # Volver a pedir el resultado no duplica la partida
    client.post("/quiz/next", headers=HX)
    page = client.get(url).text
    assert page.count(">Maxi<") - page.count("<b>Maxi</b>") == 1   # una vez en el ranking (aparte del "Jugás como")


def test_challenge_points_have_speed_bonus(client):
    r = client.post("/desafio/crear", data={"alias": "Rapido"}, follow_redirects=False)
    code = r.headers["location"].split("/")[-1]
    html = client.post(f"/d/{code}/start", data={"alias": "Rapido"}, headers=HX).text
    q = find_q(html)
    fb = client.post("/quiz/answer", data={"option": q["answer"]}, headers=HX).text
    assert "+150 puntos" in fb or "+149 puntos" in fb


def test_alias_validation_blocks_html(client):
    r = client.post("/desafio/crear", data={"alias": "<script>x</script>"})
    assert r.status_code == 400


def test_unknown_challenge_404(client):
    assert client.get("/d/noexiste").status_code == 404


def test_rate_limit(client):
    for _ in range(10):
        client.post("/desafio/crear", data={"alias": "Spam"}, follow_redirects=False)
    r = client.post("/desafio/crear", data={"alias": "Spam"}, follow_redirects=False)
    assert r.status_code == 429


def test_decide_game(client):
    html = client.post("/quien-decide/start", headers=HX).text
    for _ in range(len(decide.ITEMS)):
        item = next(i for i in decide.ITEMS if i["text"][1:] in unescape(html))
        fb = client.post("/quien-decide/answer", data={"level": item["level"]}, headers=HX).text
        assert "¡Bien!" in fb
        html = client.post("/quien-decide/next", headers=HX).text
    assert f"{len(decide.ITEMS)}/{len(decide.ITEMS)}" in html


def test_daily_question_is_one(client):
    html = client.post("/pregunta-del-dia/start", headers=HX).text
    assert "Pregunta 1 de 1" in html


def test_security_headers(client):
    r = client.get("/")
    assert r.headers["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]


def _result_id(html):
    import re
    return re.search(r"/r/([\w-]+)/og\.png", html).group(1)


def test_share_result_page_and_images(client):
    client.post("/trivia/start", data={"category": "chaco"}, headers=HX)
    html = answer_all(client, right=True)
    rid = _result_id(html)
    # Botones de redes
    for host in ["wa.me", "facebook.com/sharer", "x.com/intent/tweet", "t.me/share", "linkedin.com/sharing"]:
        assert host in html
    page = client.get(f"/r/{rid}")
    assert page.status_code == 200
    assert 'property="og:image"' in page.text and f"/r/{rid}/og.png" in page.text
    assert 'name="twitter:card" content="summary_large_image"' in page.text

    og = client.get(f"/r/{rid}/og.png")
    assert og.headers["content-type"] == "image/png" and og.content[:8] == b"\x89PNG\r\n\x1a\n"
    story = client.get(f"/r/{rid}/story.png?download=1")
    assert "attachment" in story.headers["content-disposition"]

    from io import BytesIO
    from PIL import Image
    assert Image.open(BytesIO(og.content)).size == (1200, 630)
    assert Image.open(BytesIO(story.content)).size == (1080, 1920)


def test_result_saved_once(client):
    client.post("/trivia/start", data={"category": "chaco"}, headers=HX)
    html = answer_all(client, right=True)
    again = client.post("/quiz/next", headers=HX).text
    assert _result_id(html) == _result_id(again)


def test_challenge_result_links_to_challenge(client):
    r = client.post("/desafio/crear", data={"alias": "Ana"}, follow_redirects=False)
    code = r.headers["location"].split("/")[-1]
    client.post(f"/d/{code}/start", data={"alias": "Ana"}, headers=HX)
    html = answer_all(client, right=True)
    page = client.get(f"/r/{_result_id(html)}").text
    assert f'href="/d/{code}"' in page
    assert "Ana" in page


def test_decide_result_shareable(client):
    html = client.post("/quien-decide/start", headers=HX).text
    for _ in range(len(decide.ITEMS)):
        client.post("/quien-decide/answer", data={"level": "nacion"}, headers=HX)
        html = client.post("/quien-decide/next", headers=HX).text
    assert client.get(f"/r/{_result_id(html)}/og.png").status_code == 200


def test_unknown_result_404(client):
    assert client.get("/r/nada").status_code == 404
    assert client.get("/r/nada/og.png").status_code == 404


def test_share_targets_decode_correctly():
    from urllib.parse import parse_qs, urlparse
    from vota.share import share_targets

    url = "https://votainformado.com.ar/r/abc123"
    text = "Saqué 7/8 en la trivia de Votá Informado. ¿Cuánto sabés vos? #2027 & más"
    t = share_targets(url, text)

    def qs(link):
        return {k: v[0] for k, v in parse_qs(urlparse(link).query).items()}

    assert urlparse(t["whatsapp"]).netloc == "wa.me"
    assert qs(t["whatsapp"])["text"] == f"{text} {url}"
    assert urlparse(t["x"]).netloc == "x.com"
    assert qs(t["x"]) == {"text": text, "url": url}
    assert qs(t["facebook"]) == {"u": url}
    assert qs(t["telegram"]) == {"url": url, "text": text}
    assert qs(t["linkedin"]) == {"url": url}


def test_share_images_are_light(client):
    """WhatsApp y otras redes pueden no mostrar vistas previas con imágenes muy pesadas."""
    client.post("/trivia/start", data={"category": "chaco"}, headers=HX)
    rid = _result_id(answer_all(client, right=True))
    assert len(client.get(f"/r/{rid}/og.png").content) < 300_000
    assert len(client.get(f"/r/{rid}/story.png").content) < 1_000_000


def test_result_page_full_og_tags(client):
    client.post("/trivia/start", data={"category": "chaco"}, headers=HX)
    rid = _result_id(answer_all(client, right=True))
    page = client.get(f"/r/{rid}").text
    for tag in ['og:title', 'og:description', 'og:url', 'og:image"', 'og:image:width', 'og:image:height',
                'og:site_name', 'og:locale', 'twitter:card', 'twitter:image']:
        assert tag in page, tag
    # og:image debe ser absoluta para que las redes la puedan bajar
    assert f'content="http://testserver/r/{rid}/og.png"' in page


def test_base_url_env_used_in_links(client, monkeypatch):
    monkeypatch.setenv("VOTA_PUBLIC_URL", "https://votainformado.com.ar")
    client.post("/trivia/start", data={"category": "chaco"}, headers=HX)
    html = answer_all(client, right=True)
    assert "https%3A%2F%2Fvotainformado.com.ar%2Fr%2F" in html
    rid = _result_id(html)
    assert 'content="https://votainformado.com.ar/r/' in client.get(f"/r/{rid}").text


def test_health_get_and_head(client):
    assert client.get("/health").json() == {"status": "ok", "db": "ok"}
    assert client.head("/health").status_code == 200


def test_rate_limit_uses_cdn_ip_not_spoofable_header(client, monkeypatch):
    monkeypatch.setenv("CONFIAR_IP_CDN", "true")
    for i in range(10):
        client.post("/desafio/crear", data={"alias": "Spam"}, follow_redirects=False,
                    headers={"True-Client-IP": "1.2.3.4", "X-Forwarded-For": f"9.9.9.{i}"})
    r = client.post("/desafio/crear", data={"alias": "Spam"}, follow_redirects=False,
                    headers={"True-Client-IP": "1.2.3.4", "X-Forwarded-For": "8.8.8.8"})
    assert r.status_code == 429  # cambiar X-Forwarded-For no saltea el límite


# ---------------------------------------------------------------- Gobiernos y partidos, liga y escrutinio

def test_gobiernos_category_is_balanced():
    gov = [q for q in questions.QUESTIONS if q["category"] == "gobiernos"]
    assert len(gov) >= 30
    # La respuesta correcta de cada pregunta, más lo que dicen el enunciado y la explicación.
    text = " ".join(q["text"] + " " + q["explanation"] + " " + q["options"][q["answer"]] for q in gov)
    # Cada gobierno reciente aparece varias veces: la categoría no se centra en uno solo.
    for name in ["Menem", "Alfonsín", "Néstor Kirchner", "Cristina Fernández de Kirchner", "Macri",
                 "Alberto Fernández", "Milei"]:
        assert text.count(name) >= 2, name


def test_options_are_shuffled_but_answer_by_original_index(client):
    client.post("/trivia/start", data={"category": "gobiernos"}, headers=HX)
    for _ in range(8):
        html = client.post("/quiz/next", headers=HX).text
        if "Tu resultado" in html:
            break
        q = find_q(html)
        fb = client.post("/quiz/answer", data={"option": q["answer"]}, headers=HX).text
        assert "¡Correcto!" in fb


def test_answer_stats_show_crowd_percentages(client):
    from vota import db
    db.record_answer(101, 1)
    db.record_answer(101, 1)
    db.record_answer(101, 0)
    stats = db.answer_stats(101)
    assert stats[1] >= 2 and stats[0] >= 1
    # La partida diaria muestra el escrutinio después de responder.
    html = client.post("/pregunta-del-dia/start", headers=HX).text
    q = find_q(html)
    fb = client.post("/quiz/answer", data={"option": q["answer"]}, headers=HX).text
    assert "acertó esta pregunta" in fb and "data-w=" in fb


def test_liga_first_play_counts_and_repeat_is_practice(client):
    from vota import db
    from vota.main import liga_code

    import secrets
    alias = "Liga" + secrets.token_hex(3)  # único: la base de Postgres de prueba guarda partidas anteriores
    html = client.post("/liga/start", data={"alias": alias}, headers=HX).text
    assert "Pregunta 1 de 10" in html
    res = answer_all(client, right=True)
    assert "1000" in res or "puntos" in res
    assert "Quedaste" in unescape(res)
    ranking = db.first_play_ranking(liga_code())
    mine = [r for r in ranking if r["alias"] == alias]
    assert mine
    first_points = mine[0]["points"]

    client.post("/liga/start", data={"alias": alias.lower()}, headers=HX)
    res2 = answer_all(client, right=False)
    assert "práctica" in unescape(res2)
    ranking = db.first_play_ranking(liga_code())
    assert [r for r in ranking if r["alias"].lower() == alias.lower()][0]["points"] == first_points


def test_liga_questions_same_for_everyone():
    from datetime import date
    from vota.main import liga_code, liga_ids
    code = liga_code(date(2027, 3, 3))
    assert code == "liga-2027-09"
    assert liga_ids(code) == liga_ids(code)
    assert all(questions.BY_ID[i]["category"] == "gobiernos" for i in liga_ids(code))
    assert liga_code(date(2027, 3, 1)) == liga_code(date(2027, 3, 7))


def test_liga_share_image(client):
    client.post("/liga/start", data={"alias": "Imagen"}, headers=HX)
    res = answer_all(client, right=True)
    import re
    rid = re.search(r"/r/([\w-]+)/og.png", res).group(1)
    r = client.get(f"/r/{rid}/og.png")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert "Liga semanal" in unescape(client.get(f"/r/{rid}").text) or "liga" in client.get(f"/r/{rid}").text.lower()


def test_installable_app(client):
    m = client.get("/manifest.webmanifest").json()
    assert m["display"] == "standalone" and any(i.get("purpose") == "maskable" for i in m["icons"])
    sw = client.get("/sw.js")
    assert "__ROOT__" not in sw.text and "__V__" not in sw.text and sw.headers["service-worker-allowed"] == "/"
    assert client.get("/app").status_code == 200
    home = client.get("/").text
    assert "data-app-download" in home and "style.css?v=" in home


def test_last_week_champion(client, monkeypatch):
    from datetime import date, timedelta
    from vota import db, main
    real = main.liga_code
    today = (main.datetime.now(main.timezone.utc) - main.timedelta(hours=3)).date()
    prev = real(today - timedelta(days=7))
    db.ensure_challenge(prev, "Votá Informado", main.liga_ids(prev))
    import uuid
    alias = "Campeon" + uuid.uuid4().hex[:5]       # único: en Postgres la base persiste entre corridas
    import time
    db.save_play(prev, alias, 10, int(time.time()), 1)    # siempre el puntaje más alto de la semana
    db._home_cache.clear()
    assert alias in client.get("/").text
    liga = client.get("/liga").text
    assert f"Campeón de la semana pasada: {alias}" in liga
    r = client.get("/liga/campeon.png")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"


def test_push_liga(client, monkeypatch):
    from datetime import datetime, timezone
    import pushkit
    from vota import db, main
    pub, priv = pushkit.generate_keys()
    monkeypatch.setenv("VAPID_PUBLIC_KEY", pub)
    monkeypatch.setenv("VAPID_PRIVATE_KEY", priv)
    monkeypatch.setenv("PUSH_PRUEBA", "1")
    sent = []
    monkeypatch.setattr(pushkit, "send", lambda subs, payload, on_gone=None, wait=False: sent.append((len(subs), payload)))
    assert "push.js" in client.get("/").text
    with db.conn() as c:
        c.execute("DELETE FROM vota_push_log")
    sub = {"endpoint": "https://push.example.com/v1", "keys": {"p256dh": "B" * 87, "auth": "a" * 22}}
    assert client.post("/push/suscribir", json=sub).status_code == 204
    monday = datetime(2027, 3, 8, 14, 0, tzinfo=timezone.utc)      # lunes 11:00 en Argentina
    main.liga_push_job(monday)
    main.liga_push_job(monday)                                       # no se repite
    tuesday = datetime(2027, 3, 9, 14, 0, tzinfo=timezone.utc)
    main.liga_push_job(tuesday)                                      # martes: nada
    assert len(sent) == 1 and sent[0][1]["title"] == "Arrancó la Liga de la semana" and sent[0][0] >= 1
    assert sent[0][1]["url"].endswith("/liga")
    sent.clear()
    assert client.post("/push/prueba", json={"endpoint": sub["endpoint"]}).status_code == 204
    assert sent and sent[0][1]["tag"] == "prueba"
    client.post("/push/baja", json={"endpoint": sub["endpoint"]})
    assert all(s["endpoint"] != sub["endpoint"] for s in db.all_push())


def test_alias_recordado_y_editable(client):
    r = client.post("/liga/start", data={"alias": "Recordame1"})
    assert r.status_code == 200 and "vota_alias" in r.headers.get("set-cookie", "")
    liga = client.get("/liga").text
    assert "Jugás como <b>Recordame1</b>" in liga and "data-alias-edit" in liga
    assert 'value="Recordame1"' in liga                               # el campo sigue ahí para cambiarlo
    assert "Jugás como <b>Recordame1</b>" in client.get("/desafio").text
    client.cookies.set("vota_alias", "falsificada")                    # cookie adulterada: se ignora
    client.cookies.delete("vota_session")
    assert "Jugás como" not in client.get("/liga").text


def test_favicon_por_dominio():
    from fastapi.testclient import TestClient
    import server
    c = TestClient(server.app)
    assert c.get("/favicon.ico").headers["content-type"] == "image/x-icon"
