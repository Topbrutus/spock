# SPOCK — Lecteur vocal local

SPOCK est un programme Windows qui lit à voix haute les réponses transmises par un assistant et facilite le dialogue vocal avec ChatGPT.

## Installation

Prérequis : Windows, Python 3.12 avec Tkinter, voix Windows installées, microphone et sortie audio.

Depuis le dossier du programme :

```powershell
py -3.12 -m pip install -r requirements.txt
py -3.12 spock.py
```

Le lanceur `Spock.cmd` permet également d'ouvrir SPOCK si le lanceur Python Windows est installé. L'emplacement utilisé par Topbrutus est `D:\Spock`.

## Fonctionnement

- `Parler/` : déposer un fichier TXT UTF-8 ou Markdown pour lancer sa lecture.
- `dit/` : le fichier original y est archivé après lecture réussie.
- Choisir la voix Windows, la vitesse et le volume. Les commandes Coller, Pause, Parler, Muet et Réessayer sont intégrées.
- En option, calibrer les deux positions des boutons Micro ChatGPT et Envoyer, puis activer le microphone. Le détecteur vocal ouvre la dictée et déclenche l'envoi après le délai de silence choisi. Pendant la lecture, la détection est suspendue.
- Le microphone est désactivé au démarrage. Les clics dépendent des positions réelles à l'écran : désactiver le microphone avant de déplacer une fenêtre et recalibrer avant la reprise.

## Utilisation avec un assistant IA

Copier la [prompt officielle de session SPOCK](PROMPT_SPOCK.md) dans le clavardage de l'assistant. Un outil d'accès au système de fichiers du poste, par exemple Remote Desktop Commander connecté au PC, est nécessaire pour déposer les réponses dans le dossier `Parler`.

L'assistant transmet l'essentiel de ses réponses à SPOCK plutôt que de les reproduire dans le clavardage. Les empreintes SHA-256 et autres identifiants techniques longs restent dans le chat, sans lecture vocale. Cela réduit la duplication du texte visible et la pollution sonore. Cela ne garantit pas une réduction équivalente de la consommation de jetons ou des journaux d'outils.

## Tests et état

Les scripts `test_spock.py` et `test_timing.py` accompagnent le code. Le premier utilise notamment le microphone et des clics réels dans une fenêtre de test; ne pas le lancer pendant une autre activité. Les tests ne sont pas annoncés comme rejoués pour cette publication.

Les conversations, journaux, paramètres personnels et binaires de dépendances ne sont pas publiés. Le lanceur distribué utilise Python 3.12 sans chemin propre au poste de développement.

Projet Topbrutus — version de développement.
