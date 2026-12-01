# Fiche soutenance — opsh

Rappel : 15 minutes, 4 cartes au hasard (2 CODE, 2 CONCEPT). **Chacun doit savoir les deux volets.**

---

## Pas de panique : le code est moins gros qu'il n'en a l'air

`opsh.py` fait environ 800 lignes : à peu près 600 de code et 200 de commentaires et lignes vides.
Beaucoup de ces lignes sont simples (messages d'erreur, `print`, tableaux d'alias). Vous n'avez pas besoin
de réciter le code, seulement de savoir l'expliquer : le prof ouvrira le fichier et demandera « ça fait quoi ici ? ».

**Les 5 fonctions à connaître parfaitement** (90 % des questions CODE) :

| # | Fonction | En une phrase |
|---|---|---|
| 1 | `lancer()` | **Le cœur** : crée les tubes, fait un fork par commande, branche les tubes avec dup2, exec, puis waitpid. |
| 2 | `rediriger()` | Ouvre le fichier et le branche sur 0, 1 ou 2 avec dup2. |
| 3 | `executer_commande()` | Coupe sur `->`, traduit les alias, et décide entre affectation, builtin dans le shell ou fork. |
| 4 | `b_go()` | Appelle `os.chdir` dans le shell : c'est pour ça que `go` est un builtin. |
| 5 | `sur_sigchld()` | Handler SIGCHLD : `waitpid(WNOHANG)` sur les jobs `&`, donc pas de zombie. |

**Les autres, à connaître dans les grandes lignes** :

| Fonction | En une phrase |
|---|---|
| `repl()` | Boucle : afficher `opsh>`, lire la ligne, exécuter, recommencer. Lit aussi `~/.opshrc` et l'historique. |
| `decouper()` | Parcourt la commande lettre par lettre pour former les mots : guillemets, `$VAR`, `$(...)`, opérateurs. |
| `expansion()` / `valeur()` | Remplacent `$X`, `${X}`, `$?`, `$!` par leur valeur. |
| `substitution()` | `$(cmd)` : fork d'un fils dont la sortie est un tube ; le père lit le tube. |
| `couper_instructions()` + `lire_bloc()` | Coupent le texte sur `;` et les retours à la ligne, puis construisent l'arbre `if`/`for`/`while`. |
| `executer_arbre()` | Exécute l'arbre ; une condition est vraie si son code de retour vaut **0**. |
| `builtin_dans_shell()` | Sauvegarde 0/1/2, redirige, lance le builtin, puis restaure. |

### Plan de travail conseillé pour le groupe (environ 1 semaine)

1. **Jour 1, ensemble** : lancer opsh dans WSL, faire la démo, puis lire `lancer()` ensemble à voix haute.
2. **Jours 2 et 3** : chacun prend une partie et la présente aux autres en 5 minutes.
   - Personne A : PARTIES 1 et 6 (constantes, REPL, `main`)
   - Personne B : PARTIE 3 (`decouper`, `expansion`, `substitution`)
   - Personne C : PARTIE 4 (`executer_commande`, `lancer`, `rediriger`, `sur_sigchld`)
   - Personne D : PARTIES 2 et 5 (`if`/`for`/`while`, builtins)
3. **Jours 4 et 5** : échanger les rôles. Chacun pose à un autre les questions ci-dessous, au hasard.
4. **Veille** : simulation avec des cartes CODE et CONCEPT tirées au hasard.

---

## Partie CONCEPT

### Programme vs processus
- **Programme** : fichier exécutable sur le disque (`/usr/bin/ls`). Il est passif.
- **Processus** : programme **en cours d'exécution**, avec un PID, de la mémoire (code, données, pile), des
  fichiers ouverts, un dossier courant et un état (R en cours, S endormi, Z zombie).
- Lancer `list` deux fois crée **2 processus** à partir d'**1 programme**.

### fork / exec / wait
- `fork()` **copie** le processus. Il revient deux fois : `0` dans le fils, le PID du fils dans le père.
- `execvp()` **remplace** le programme du processus par un autre. Le PID reste le même. S'il réussit, il
  **ne revient jamais**.
- `waitpid()` : le père attend la fin du fils et récupère son code de retour.
- **Pourquoi deux étapes ?** Entre fork et exec, le fils prépare ses redirections et ses tubes (`dup2`)
  sans toucher au shell.

### Zombie / orphelin
- **Zombie** : le fils est fini, mais le père n'a pas fait `wait`. Il reste une ligne `Z` dans `ps`.
  → opsh fait `waitpid` au premier plan, et utilise SIGCHLD pour les processus lancés avec `&`.
- **Orphelin** : le père meurt avant le fils. Le fils est adopté par **init / systemd (PID 1)**.

### Redirections (descripteurs 0/1/2)
- 0 = stdin (clavier), 1 = stdout (écran), 2 = stderr (erreurs).
- `say hi > f.txt` : on ouvre `f.txt`, puis `dup2(fd, 1)` : ce qui va sur 1 va dans le fichier.
- `>` vide le fichier (`O_TRUNC`), `>>` ajoute à la fin (`O_APPEND`), `<` lit depuis le fichier (sur 0).

### Pipes comme IPC
- `pipe()` = tampon **dans le noyau**, avec un bout lecture et un bout écriture.
- `a -> b` : la sortie de `a` va dans le tube, l'entrée de `b` lit le tube. Les deux tournent **en même temps**.
- Il faut **fermer les bouts inutiles**, sinon `b` attend la fin (EOF) indéfiniment.

### Signaux
- Notification envoyée par le noyau à un processus. Ctrl-C envoie **SIGINT** (2) ; la fin d'un fils envoie **SIGCHLD** au père.
- Ctrl-C ne tue pas opsh : pendant qu'il attend un fils, opsh **ignore** SIGINT (`SIG_IGN`), alors que le
  fils a remis le comportement par défaut (`SIG_DFL`) et meurt.
- Un processus tué par un signal a le code **128 + n° du signal**. Ctrl-C donne 130 : `say $?` affiche 130.

### Pourquoi `go` (cd) est un builtin
- Le dossier courant appartient **à chaque processus**.
- Si `go` était un programme : fork, le **fils** change de dossier, le fils meurt… et le shell n'a pas bougé.
- Il faut donc appeler `chdir` **dans le shell lui-même**. Même chose pour `quit` et `export`.

### Mode utilisateur vs noyau
- opsh tourne en **mode utilisateur** : il n'a pas le droit de créer un processus ni de toucher le disque lui-même.
- Il fait un **appel système** (`fork`, `open`, `pipe`…) : le processeur passe en **mode noyau**, le noyau
  fait le travail, puis revient. Chaque `os.xxx` utilisé dans opsh est un appel système.
- Pour les voir : `strace -f ./opsh -c 'say hi -> wc -c'`.

### PATH / environnement
- `PATH` = liste de dossiers où `execvp` cherche les programmes. Si rien n'est trouvé : « commande introuvable », code 127.
- **Environnement** : variables copiées dans chaque fils.
  - `export X=1` : les programmes lancés voient X.
  - `X=1` sans export : seul le shell la connaît. Démo : `D=rouge` puis `sh -c 'echo $D'` affiche une ligne vide.

---

## Partie CODE : le bloc à savoir réexpliquer sans le fichier

```python
pid = os.fork()
if pid == 0:                          # FILS
    os.dup2(tube_precedent_lecture, 0)   # si ce n'est pas la 1re commande
    os.dup2(tube_suivant_ecriture, 1)    # si ce n'est pas la dernière
    fermer tous les tubes
    rediriger(redirections)           # > >> <
    os.execvp(argv[0], argv)          # ne revient jamais
    # si on arrive ici : commande introuvable -> os._exit(127)
# PÈRE
fermer tous les tubes
os.waitpid(pid, 0)                    # sauf si & : on n'attend pas
```

## Questions pièges probables

1. **Si le père ne ferme pas les tubes ?** `wc -l` attend EOF indéfiniment, et le shell reste bloqué.
2. **Pourquoi `sys.stdout.flush()` avant `fork` ?** Le texte encore en attente serait copié dans le fils et
   s'afficherait deux fois.
3. **Pourquoi `os._exit` et pas `sys.exit` dans le fils ?** `sys.exit` lève une exception qui pourrait
   faire continuer le fils comme un deuxième shell. `os._exit` arrête le processus immédiatement.
4. **`say` est un builtin, comment marche `say hi -> wc -c` ?** Dans un pipeline, le builtin est lancé dans
   un fils forké (voir `lancer()`, « builtin dans un pipeline »).
5. **`'$HOME'` vs `"$HOME"` ?** Les apostrophes bloquent l'expansion ; les guillemets la font.
6. **Pourquoi pas `subprocess` ?** `subprocess` cache fork et exec. Le sujet veut qu'on les comprenne, donc
   on les utilise directement.
7. **Pourquoi pas `waitpid(-1)` dans le handler SIGCHLD ?** Il récupérerait aussi les processus au premier
   plan, que `lancer()` est en train d'attendre.
