# opsh — Mini-shell en Python

> Projet semestriel **Systèmes d'Exploitation** — UIR / ESIN — Projet 2 (Challenging)
>
> Groupe **KEYS**: `IHLAL`, `ELHADRI`, `KAMIL`, `ELKHADIMI` — Groupe de TP : `A`

**opsh** est un interpréteur de commandes écrit en Python. Il lit une commande, la découpe, puis la lance
avec les **vrais appels système** du noyau (`fork`, `execvp`, `waitpid`, `pipe`, `dup2`), exposés par le
module `os`. Il reproduit les mécanismes de Bash avec des **commandes renommées** et un pipe `->` à la
place de `|`.

## Fonctionnalités

| Jalon | Contenu |
|---|---|
| 1 | Boucle REPL `opsh>` → lecture → découpage par `->` → `os.fork()` + `os.execvp()` + `os.waitpid()` |
| 2 | Builtins et alias de la table ; redirections `>` `>>` `<` (et `2>`) |
| 3 | Pipes `->` (autant de commandes que voulu) ; arrière-plan `&` ; signaux `SIGINT` (Ctrl-C) et `SIGCHLD` |
| 4 | Variables : `$VAR`, `${VAR}`, `export`, `$?`, `$!` (et `$$`, `$#`, `$1`…) |
| 5 | Substitution `$(...)` et `` `...` `` ; fichier `~/.opshrc` ; historique (`past`, flèches) ; complétion (Tab) |
| 6 | Mode script `opsh script.opsh` avec `if`/`else`/`fi`, `for`/`do`/`done`, `while`/`do`/`done` |

### Builtins (exécutés dans le processus du shell, sans fork)

| bash | opsh | | bash | opsh |
|---|---|---|---|---|
| `cd` | `go` | | `help` | `info` |
| `exit` | `quit` | | `history` | `past` |
| `pwd` | `path` | | — | `osinfo` |
| `echo` | `say` | | — | `export` |

### Alias (programmes externes, lancés avec fork + exec)

`list`→`ls` · `show`→`cat` · `copy`→`cp` · `move`→`mv` · `del`→`rm` · `newdir`→`mkdir` · `newfile`→`touch`

Le pipe s'écrit `->` : `show f.txt -> wc -l`.

## Installation et exécution

opsh utilise des appels système Linux (`fork`, signaux) : il **ne marche pas sous Windows natif**.
Sous Windows, utiliser **WSL (Ubuntu)**. Il faut **Python 3.9 ou plus récent**, sans bibliothèque externe.

```bash
git clone https://github.com/kenzxihlal/opsh-keys.git
cd opsh-keys/code
chmod +x opsh tests/test_opsh.sh
```

### Mode interactif

```bash
./opsh
```

```
opsh> list
opsh> go ..
opsh> path
opsh> say hello > f.txt
opsh> show f.txt
opsh> show f.txt -> wc -l
opsh> sleep 10 &
opsh> ps
opsh> osinfo
opsh> quit
```

Facultatif : fichier de configuration lu au démarrage.

```bash
cp opshrc.example ~/.opshrc
```

### Mode script

```bash
./opsh exemples/script.opsh Ali Sara
```

### Exécuter une seule commande

```bash
./opsh -c 'say hello -> tr a-z A-Z'
```

### Tests automatiques (32 tests)

```bash
./tests/test_opsh.sh
```

## Structure

```
.
├── README.md
├── report.pdf                 rapport (2 à 4 pages)
├── demo.mp4                   vidéo de démonstration (caméra ouverte)
└── code/
    ├── opsh                   lanceur (./opsh)
    ├── opsh.py                le shell, commenté, en 6 parties
    ├── opshrc.example         exemple de ~/.opshrc
    ├── exemples/script.opsh   script de démonstration (if / for / while)
    ├── exemples/demo_soutenance.md
    └── tests/test_opsh.sh     tests automatiques
```

## Comment marche opsh.py

```
REPL (repl)                      lit une ligne au clavier
  └─ executer_texte              analyser() : coupe sur ; et retour à la ligne, construit if/for/while
       └─ executer_arbre         parcourt l'arbre
            └─ executer_commande decouper() : mots, guillemets, $VAR, $(...), opérateurs -> > < &
                 ├─ X=valeur          → variable du shell
                 ├─ builtin seul      → builtin_dans_shell()  (pas de fork : go doit changer le shell)
                 └─ sinon             → lancer() : pipe + fork + dup2 + execvp + waitpid
SIGCHLD → sur_sigchld()          récupère les processus lancés avec & (pas de zombie)
```

## Limites

Pas de `&&` / `||`, pas de `elif`, pas de fonctions shell, pas de job control (`fg`/`bg`).
Ctrl-Z est ignoré.
