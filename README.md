# Donald IA - bot qui repond a ta place

Bot Telegram qui repond dans tes conversations privees, en ton nom, via l'automatisation
d'echange (mode secretarie). Il utilise Google Gemini pour rediger les reponses.

## Ce que fait le bot

- Repond a chaque message prive recu, dans les conversations que tu lui autorises
- Profil professionnel : description longue et courte deja installees cote Telegram, et menu de commandes /start, /statut, /pause, /reprendre, /aide
- Repond en francais simple, bref, sans engagement de prix ni de rendez-vous
- T'envoie une copie de chaque reponse envoyee
- Commandes pour toi seul : /start presente l'assistant, /statut donne l'etat, /pause suspend les reponses, /reprendre les reactive

## Installation gratuite, dans l'ordre

### 1. Cle Gemini (gratuite)
1. Va sur https://aistudio.google.com/apikey
2. Connecte-toi avec un compte Google, clique sur "Create API key"
3. Copie la cle, elle ressemble a AIza...

### 2. Compte GitHub (gratuit)
1. Cree un compte sur https://github.com
2. New repository, nom : donald-ia-bot, coche Public, puis Create
3. "uploading an existing file", depose les trois fichiers : main.py, requirements.txt, render.yaml
4. Commit changes

### 3. Compte Render (gratuit)
1. Va sur https://render.com, Sign up, choisis "GitHub" pour te connecter
2. New, puis Web Service, choisis le depot donald-ia-bot
3. Render lit render.yaml. Verifie : Runtime Python, Plan Free
4. Dans Environment, ajoute trois variables :
   - BOT_TOKEN : le jeton donne par @BotFather pour Donald_IA_bot
   - GEMINI_API_KEY : la cle de l'etape 1
   - OWNER_ID : ton identifiant numerique Telegram (obtiens-le en ecrivant a @userinfobot)
5. Create Web Service, attends la fin du deploiement, l'adresse ressemble a
   https://donald-ia-bot.onrender.com

### 4. Empecher la mise en veille (gratuit)
1. Va sur https://cron-job.org, cree un compte gratuit
2. Cree un cron : URL = l'adresse Render ci-dessus, toutes les 10 minutes
Le service gratuit de Render s'endort apres 15 minutes sans visite : ce clic le garde eveille.

### 5. Brancher le bot a ton compte
1. Dans Telegram, l'automatisation d'echange existe sur la version web : https://web.telegram.org/k/
2. Parametres, Chat Automation
3. Bot Username : Donald_IA_bot
4. Choisis "Only Selected Chats" et ajoute les conversations autorisees,
   ou "All Private Chats Except..." et exclus tes proches
5. Autorise "Reply to messages", et rien d'autre

## Important

- Le bot ne peut repondre que dans les conversations privees qui ont recu un message
  dans les dernieres 24 heures. Il ne peut pas ecrire le premier, ni intervenir dans les groupes.
- Il lit les conversations que tu lui ouvres : ne lui donne pas acces a tout sans reflection.
- Remplacer ManyBot : ce bot utilise le meme jeton, il faut supprimer le webhook ManyBot
  une seule fois, sinon le bot ne recoit rien. Commande a lancer depuis un navigateur :
  https://api.telegram.org/bot<JETON>/deleteWebhook
- Ne partage jamais le jeton ni la cle Gemini, et ne les mets pas dans le depot GitHub :
  elles se saisissent uniquement dans Render, dans Environment.

## Cout

0 F. Gemini a un quota gratuit suffisant pour un usage personnel, Render aussi.
Si le quota Gemini est depasse, le bot repond par un message d'attente.
