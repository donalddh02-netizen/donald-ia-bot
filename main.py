"""Donald IA - bot secretarie Telegram.
Repond aux messages prives a la place du proprietaire via le mode Business/Secretary.
Dependances: requests uniquement.
"""
import os, json, time, logging, threading, http.server, socketserver
import requests

TOKEN = os.environ.get("BOT_TOKEN", "").strip()
GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
OWNER_ID = os.environ.get("OWNER_ID", "").strip()
PORT = int(os.environ.get("PORT", "10000"))

MODELS = [m.strip() for m in os.environ.get(
    "GEMINI_MODEL",
    "gemini-3.8-flash,gemini-3.6-flash,gemini-3.5-flash-lite,gemini-flash-latest,gemini-2.5-flash-lite"
).split(",") if m.strip()]

OPENROUTER_KEY = os.environ.get("OPENROUTER_API_KEY", "").strip()
OPENROUTER_MODELS = [m.strip() for m in os.environ.get(
    "OPENROUTER_MODEL",
    "meta/muse-ember-1.1:free,nvidia/nemotron-3-ultra-550b-a55b:free,openrouter/free"
).split(",") if m.strip()]

PERSONA = os.environ.get("PERSONA", (
    "Tu es l'assistant personnel de Donald, au Benin. Tu reponds a sa place a ses messages "
    "prives, en francais simple, poli et bref (deux ou trois phrases). Tu ne promets jamais "
    "un prix, un rendez-vous ou un engagement: dans ce cas tu reponds que Donald te repondra "
    "lui-meme rapidement. Tu ne donnes aucune information financiere ou personnelle. "
    "Tu utilises un ou deux emojis pertinents par message, jamais plus de trois, et tu ne "
    "remplaces pas les mots par des emojis. Tu reponds en texte simple, sans asterisques, "
    "sans diese, sans listes a puces, en deux ou trois phrases, completes."
)).strip()

EXTRA = os.environ.get("EXTRA_CONTEXT", "").strip()
SYSTEM = PERSONA + ("\n\nInformations utiles sur Donald, a utiliser si on te les demande : " + EXTRA if EXTRA else "")

API = "https://api.telegram.org/bot" + TOKEN
HISTORY = {}
PAUSED = {"value": False}
MAX_TURNS = 8

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def tg(method, **payload):
    try:
        r = requests.post(API + "/" + method, json=payload, timeout=40)
        data = r.json()
        if not data.get("ok"):
            logging.warning("API %s: %s", method, data)
        return data
    except Exception as e:
        logging.warning("API %s erreur: %s", method, e)
        return {"ok": False}


def gemini(model, contents):
    url = "https://generativelanguage.googleapis.com/v1beta/models/" + model + ":generateContent"
    base = {
        "systemInstruction": {"parts": [{"text": SYSTEM}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.6, "maxOutputTokens": 1500},
    }
    variants = [
        {"thinkingConfig": {"thinkingLevel": "LOW"}},
        {"thinkingConfig": {"thinkingBudget": 0}},
        {},
    ]
    last = None
    for extra in variants:
        body = dict(base)
        body["generationConfig"] = dict(base["generationConfig"], **extra)
        last = requests.post(url, params={"key": GEMINI_KEY}, json=body, timeout=45)
        if last.status_code != 400:
            return last
    return last


def ask_gemini(user_name, text):
    key = "chat:" + user_name
    turns = list(HISTORY.get(key, []))
    turns.append({"role": "user", "parts": [{"text": text}]})
    contents = turns[-MAX_TURNS:]
    for model in MODELS:
        try:
            r = gemini(model, contents)
            if r.status_code != 200:
                logging.warning("Gemini %s HTTP %s: %s", model, r.status_code, r.text[:300])
                continue
            data = r.json()
            cand = data.get("candidates") or []
            if not cand:
                logging.warning("Gemini %s sans candidat: %s", model, str(data)[:300])
                continue
            parts = cand[0].get("content", {}).get("parts", [])
            answer = "".join(p.get("text", "") for p in parts).strip()
            if not answer:
                logging.warning("Gemini %s reponse vide: %s", model, str(data)[:300])
                continue
            logging.info("Gemini OK avec %s", model)
            turns.append({"role": "model", "parts": [{"text": answer}]})
            HISTORY[key] = turns
            return answer
        except Exception as e:
            logging.warning("Gemini %s exception: %s", model, e)
    logging.warning("Aucun modele Gemini n'a repondu a cette passe")
    return None


def ask_openrouter(user_name, text):
    if not OPENROUTER_KEY:
        return None
    key = "chat:" + user_name
    turns = list(HISTORY.get(key, []))
    msgs = [{"role": "system", "content": SYSTEM}]
    for t in turns[-MAX_TURNS:]:
        role = "assistant" if t.get("role") == "model" else "user"
        msgs.append({"role": role, "content": "".join(p.get("text", "") for p in t.get("parts", []))})
    msgs.append({"role": "user", "content": text})
    for model in OPENROUTER_MODELS:
        try:
            r = requests.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={
                    "Authorization": "Bearer " + OPENROUTER_KEY,
                    "Content-Type": "application/json",
                    "HTTP-Referer": "https://donald-ia-bot.onrender.com",
                    "X-Title": "Donald IA",
                },
                json={"model": model, "messages": msgs, "temperature": 0.6, "max_tokens": 1500},
                timeout=60,
            )
            if r.status_code != 200:
                logging.warning("OpenRouter %s HTTP %s: %s", model, r.status_code, r.text[:300])
                continue
            data = r.json()
            choices = data.get("choices") or []
            answer = (choices[0].get("message", {}).get("content") or "").strip() if choices else ""
            if not answer:
                logging.warning("OpenRouter %s reponse vide: %s", model, str(data)[:300])
                continue
            logging.info("OpenRouter OK avec %s", model)
            turns.append({"role": "user", "parts": [{"text": text}]})
            turns.append({"role": "model", "parts": [{"text": answer}]})
            HISTORY[key] = turns
            return answer
        except Exception as e:
            logging.warning("OpenRouter %s exception: %s", model, e)
    return None


def ask_ai(user_name, text):
    """Cascade: tous les Gemini, puis tous les OpenRouter, et on recommence une fois."""
    for attempt in (1, 2):
        answer = ask_gemini(user_name, text)
        if answer:
            return answer
        logging.warning("Gemini epuise (passe %s), bascule sur OpenRouter", attempt)
        answer = ask_openrouter(user_name, text)
        if answer:
            return answer
        if attempt == 1:
            logging.warning("Aucun modele n'a repondu, seconde passe dans 3 secondes")
            time.sleep(3)
    logging.error("Echec de tous les modeles apres deux passes")
    return None


def handle_business(msg, business_connection_id):
    if PAUSED["value"]:
        return
    chat_id = msg.get("chat", {}).get("id")
    text = (msg.get("text") or msg.get("caption") or "").strip()
    if not chat_id:
        return
    sender = msg.get("from", {})
    name = (sender.get("first_name") or "Contact").strip()
    if not text:
        tg("sendMessage", business_connection_id=business_connection_id, chat_id=chat_id,
           text="Bonjour, je ne lis pas encore les fichiers. Donald vous repondra des que possible.")
        return
    answer = ask_ai(name, name + " ecrit: " + text)
    if not answer:
        answer = "Bonjour, Donald a bien recu votre message et vous repondra des que possible."
    tg("sendMessage", business_connection_id=business_connection_id, chat_id=chat_id, text=answer)
    if OWNER_ID:
        tg("sendMessage", chat_id=OWNER_ID,
           text="Reponse envoyee a " + name + " :\n\n" + answer[:600])


def handle_owner(msg):
    chat_id = msg.get("chat", {}).get("id")
    text = (msg.get("text") or "").strip().lower().split("@")[0]
    if str(chat_id) != OWNER_ID:
        tg("sendMessage", chat_id=chat_id, text="Bonjour, ce bot repond aux messages de Donald.")
        return
    stop_words = ("/off", "off", "/pause", "pause")
    start_words = ("/on", "on", "/start", "start", "/reprendre", "reprendre")
    if text in stop_words:
        PAUSED["value"] = True
        tg("sendMessage", chat_id=chat_id, text="Reponses automatiques suspendues. Tu as la main.")
    elif text in start_words:
        PAUSED["value"] = False
        tg("sendMessage", chat_id=chat_id,
           text="Donald IA est actif. Je reponds a ta place dans les conversations autorisees.")
    elif text in ("/statut", "statut", "/status", "status"):
        tg("sendMessage", chat_id=chat_id,
           text="Etat : " + ("suspendu" if PAUSED["value"] else "actif"))
    elif text in ("/aide", "aide", "/help", "help"):
        tg("sendMessage", chat_id=chat_id,
           text="Commandes : /start presente l'assistant, /statut donne l'etat, "
                "/pause suspend les reponses, /reprendre les reactive.")
    elif text:
        answer = ask_ai("Donald", text)
        tg("sendMessage", chat_id=chat_id,
           text=answer or "Je n'ai pas de reponse pour l'instant. Verifie la cle Gemini dans Render.")


def poll():
    offset = 0
    while True:
        try:
            r = requests.get(API + "/getUpdates",
                             params={"offset": offset, "timeout": 30,
                                     "allowed_updates": json.dumps(
                                         ["message", "business_connection", "business_message",
                                          "edited_business_message"])},
                             timeout=50)
            data = r.json()
            for upd in data.get("result", []):
                offset = upd["update_id"] + 1
                if "business_message" in upd:
                    bc = upd.get("business_connection_id") or upd["business_message"].get("business_connection_id")
                    handle_business(upd["business_message"], bc)
                elif "message" in upd:
                    handle_owner(upd["message"])
        except Exception as e:
            logging.warning("poll: %s", e)
            time.sleep(3)


class Health(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = b"ok"
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *a):
        return


def main():
    if not TOKEN or not (GEMINI_KEY or OPENROUTER_KEY):
        logging.error("BOT_TOKEN et au moins une cle (GEMINI_API_KEY ou OPENROUTER_API_KEY) sont obligatoires")
        return
    me = tg("getMe")
    logging.info("Bot: %s", me.get("result", {}).get("username"))
    logging.info("Modeles essayes: %s", ", ".join(MODELS))
    threading.Thread(target=poll, daemon=True).start()
    with socketserver.TCPServer(("", PORT), Health) as srv:
        srv.allow_reuse_address = True
        srv.serve_forever()


if __name__ == "__main__":
    main()
