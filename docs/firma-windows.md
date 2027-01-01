# Firmare Atlante per Windows con SignPath Foundation

SignPath Foundation firma gratis i progetti open source. In Windows l'autore mostrato è **SignPath Foundation**, non Martini Multimedia, e SmartScreen può comunque avvisare finché il file non si è fatto una reputazione.

Condizioni del programma: <https://signpath.org/terms>. Regole di firma del progetto: [code-signing-policy.md](code-signing-policy.md).

## 1. Compilare su GitHub

1. Su GitHub apri **Actions > Windows > Run workflow** e lascia **Firma: nessuna**.
2. Alla fine scarica l'artefatto e prova l'installer.

## 2. Configurare dopo l'approvazione

Su [SignPath](https://app.signpath.io):

1. Attiva la verifica in due passaggi.
2. Aggiungi il sistema di compilazione predefinito **GitHub.com** e collegalo al progetto. Il progetto deve avere lo slug `atlante` e come repository `https://github.com/inalto/atlante`.
3. Crea due configurazioni degli artefatti, con slug `programma` e `installer`, incollando i file di `packaging/windows/signpath/`.
4. Controlla le regole di firma `test-signing` e `release-signing`. Per la seconda: approvazione manuale, verifica dell'origine e solo il ramo `main`.
5. Crea un utente per la compilazione (CI user), autorizzalo a inviare richieste con entrambe le regole e copia il suo token.

Se SignPath ha già creato progetto o regole con altri slug, vanno cambiati in `.github/workflows/windows.yml`.

Su GitHub:

1. Installa l'app [SignPath](https://github.com/apps/signpath) solo sul repository `atlante`.
2. In **Settings > Secrets and variables > Actions** crea il secret `SIGNPATH_API_TOKEN` con il token.
3. Nella scheda **Variables** crea `SIGNPATH_ORGANIZATION_ID` con l'identificativo dell'organizzazione SignPath.

Il token va incollato solo lì: mai in un file, in una chat o in un messaggio.

## 3. Firmare una versione

1. Avvia **Actions > Windows > Run workflow** con **test-signing**. Serve a provare la configurazione: Windows non riconosce quel certificato.
2. Se va bene, ripeti con **release-signing**.
3. Approva su SignPath le due richieste, prima il programma e poi l'installer. Ognuna aspetta al massimo 90 minuti.
4. Scarica l'artefatto finale e pubblica quei file: zip, installer e somme.

Gli altri sistemi non cambiano: il Mac resta firmato da Martini Multimedia.

## Da verificare alla prima prova

- Inno Setup riempie di spazi nome e versione dell'installer. Se SignPath li confronta alla lettera, la richiesta dell'installer fallisce: in quel caso va corretto `installer.xml`.
- Il programma di disinstallazione creato da Inno Setup resta non firmato.
- I test che usano la scheda grafica non girano su GitHub: vanno eseguiti in locale prima di ogni versione.
