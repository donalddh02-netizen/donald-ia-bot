"""Donald IA - bot secretarie Telegram.
Repond aux messages prives a la place du proprietaire via le mode Business/Secretary.
Dependances: requests uniquement.
"""
import os, json, time, logging, threading, http.server, socketserver
import requests

TOKEN = os.environ.get("BOT_TOKEN", "").strip()
GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
OWNER_ID = os.environ.get("OWNER_ID", "").strip()
OWNER_USERNAMES = [u.strip().lower().lstrip("@") for u in os.environ.get("OWNER_USERNAME", "").split(",") if u.strip()]
PORT = int(os.environ.get("PORT", "10000"))
GEMINI_TIMEOUT = float(os.environ.get("GEMINI_TIMEOUT", "20"))
OPENROUTER_TIMEOUT = float(os.environ.get("OPENROUTER_TIMEOUT", "25"))

MODELS = [m.strip() for m in os.environ.get(
    "GEMINI_MODEL",
    "gemini-3.8-flash,gemini-3.6-flash,gemini-3.5-flash-lite,gemini-flash-latest,gemini-2.5-flash-lite"
).split(",") if m.strip()]

OR_KEYS = [k.strip() for k in os.environ.get("OPENROUTER_API_KEY", "").split(",") if k.strip()]
OPENROUTER_KEY = OR_KEYS[0] if OR_KEYS else ""
OR_KEY_INDEX = {"i": 0}
ONLY_OPENROUTER = os.environ.get("OPENROUTER_ONLY", "").strip().lower() in ("1", "true", "oui", "yes", "on")
OPENROUTER_FIRST = os.environ.get("OPENROUTER_FIRST", "").strip().lower() in ("1", "true", "oui", "yes", "on")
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
    "sans diese, sans listes a puces, en deux ou trois phrases, completes. "
    "Tu ne salues qu'une seule fois par jour et par personne : si vous vous etes deja "
    "parle dans la meme journee, tu entres directement dans le sujet, sans bonjour ni rebonjour."
)).strip()

EXTRA = os.environ.get("EXTRA_CONTEXT", "").strip()
SYSTEM = PERSONA + ("\n\nInformations utiles sur Donald, a utiliser si on te les demande : " + EXTRA if EXTRA else "")

API = "https://api.telegram.org/bot" + TOKEN
HISTORY = {}
GREETED = {}
PAUSED = {"value": False}

QUESTIONS_CLIENTS = {
    "/services": "Quels services proposes-tu exactement ?",
    "/boutique": "Que vend la boutique Donald Shop et comment commander ?",
    "/appartements": "Quels appartements sont disponibles et a quel prix ?",
    "/livres": "Quels livres vends-tu et comment se les procurer ?",
    "/contact": "Comment joindre Donald et prendre rendez-vous ?",
}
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
        last = requests.post(url, params={"key": GEMINI_KEY}, json=body, timeout=GEMINI_TIMEOUT)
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


def or_key():
    if not OR_KEYS:
        return ""
    return OR_KEYS[OR_KEY_INDEX["i"] % len(OR_KEYS)]


def or_rotate():
    if len(OR_KEYS) > 1:
        OR_KEY_INDEX["i"] = (OR_KEY_INDEX["i"] + 1) % len(OR_KEYS)
        logging.warning("Cle OpenRouter %s mise de cote, passage a la cle suivante", OR_KEY_INDEX["i"])
        return True
    return False


def ask_openrouter(user_name, text):
    if not OR_KEYS:
        return None
    key = "chat:" + user_name
    turns = list(HISTORY.get(key, []))
    msgs = [{"role": "system", "content": SYSTEM}]
    for t in turns[-MAX_TURNS:]:
        role = "assistant" if t.get("role") == "model" else "user"
        msgs.append({"role": role, "content": "".join(p.get("text", "") for p in t.get("parts", []))})
    msgs.append({"role": "user", "content": text})
    for model in OPENROUTER_MODELS:
        for essai in range(len(OR_KEYS)):
            current = or_key()
            try:
                r = requests.post(
                    "https://openrouter.ai/api/v1/chat/completions",
                    headers={
                        "Authorization": "Bearer " + current,
                        "Content-Type": "application/json",
                        "HTTP-Referer": "https://donald-ia-bot.onrender.com",
                        "X-Title": "Donald IA",
                    },
                    json={"model": model, "messages": msgs, "temperature": 0.6, "max_tokens": 1500},
                    timeout=OPENROUTER_TIMEOUT,
                )
                if r.status_code in (402, 429):
                    logging.warning("OpenRouter %s quota atteint avec la cle courante (HTTP %s)", model, r.status_code)
                    if or_rotate():
                        continue
                    break
                if r.status_code != 200:
                    logging.warning("OpenRouter %s HTTP %s: %s", model, r.status_code, r.text[:300])
                    break
                data = r.json()
                choices = data.get("choices") or []
                answer = (choices[0].get("message", {}).get("content") or "").strip() if choices else ""
                if not answer:
                    logging.warning("OpenRouter %s reponse vide: %s", model, str(data)[:300])
                    break
                logging.info("OpenRouter OK avec %s (cle %s)", model, OR_KEY_INDEX["i"])
                turns.append({"role": "user", "parts": [{"text": text}]})
                turns.append({"role": "model", "parts": [{"text": answer}]})
                HISTORY[key] = turns
                return answer
            except Exception as e:
                logging.warning("OpenRouter %s exception: %s", model, e)
                break
    return None


def ask_ai(user_name, text):
    """Cascade: tous les Gemini, puis tous les OpenRouter, et on recommence une fois."""
    for attempt in (1, 2):
        if ONLY_OPENROUTER:
            answer = ask_openrouter(user_name, text)
        elif OPENROUTER_FIRST:
            answer = ask_openrouter(user_name, text)
            if not answer:
                logging.warning("OpenRouter epuise (passe %s), relais par Gemini", attempt)
                answer = ask_gemini(user_name, text)
        else:
            answer = ask_gemini(user_name, text)
            if not answer:
                logging.warning("Gemini epuise (passe %s), bascule sur OpenRouter", attempt)
                answer = ask_openrouter(user_name, text)
        if answer:
            return answer
        if attempt == 1:
            logging.warning("Aucun modele n'a repondu, seconde passe dans 3 secondes")
            time.sleep(3)
    logging.error("Echec de tous les modeles apres deux passes")
    return None


def greeting_note(chat_id):
    """Rappelle au modele s'il doit saluer ou non, une seule salutation par jour et par contact."""
    today = time.strftime("%Y-%m-%d")
    key = str(chat_id)
    if GREETED.get(key) == today:
        return " Consigne de style: ne mets aucune salutation, tu as deja salue cette personne aujourd'hui, entre directement dans le sujet."
    GREETED[key] = today
    return " Consigne de style: tu peux la saluer brievement, c'est ton premier message du jour avec elle."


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
    answer = ask_ai(name, name + " ecrit: " + text + greeting_note(chat_id))
    if not answer:
        answer = "Bonjour, Donald a bien recu votre message et vous repondra des que possible."
    tg("sendMessage", business_connection_id=business_connection_id, chat_id=chat_id, text=answer)
    if OWNER_ID:
        tg("sendMessage", chat_id=OWNER_ID,
           text="Reponse envoyee a " + name + " :\n\n" + answer[:600])


def is_owner(msg):
    chat = str(msg.get("chat", {}).get("id") or "")
    if OWNER_ID and chat == OWNER_ID:
        return True
    uname = (msg.get("from", {}).get("username") or "").strip().lower()
    return bool(uname) and uname in OWNER_USERNAMES


def handle_owner(msg):
    chat_id = msg.get("chat", {}).get("id")
    text = (msg.get("text") or "").strip().lower().split("@")[0]
    if text in ("/qui", "/id"):
        uname = (msg.get("from", {}).get("username") or "aucun")
        tg("sendMessage", chat_id=chat_id,
           text="Ton identifiant Telegram : " + str(chat_id) + " (pseudo : @" + uname + ")")
        return
    if not is_owner(msg):
        question = QUESTIONS_CLIENTS.get(text, text)
        if not question:
            question = "Bonjour, que puis-je faire pour vous ?"
        name = (msg.get("from", {}).get("first_name") or "un visiteur").strip()
        answer = ask_ai(name, name + " demande: " + question + greeting_note(chat_id))
        if not answer:
            answer = "Bonjour, Donald a bien recu votre message et vous repondra des que possible."
        tg("sendMessage", chat_id=chat_id, text=answer)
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
    if not TOKEN or (not OR_KEYS if (ONLY_OPENROUTER or OPENROUTER_FIRST) else not (GEMINI_KEY or OR_KEYS)):
        logging.error("BOT_TOKEN et la cle du fournisseur choisi sont obligatoires (OpenRouter seul si OPENROUTER_ONLY)")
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
