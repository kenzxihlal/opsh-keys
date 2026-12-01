#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
opsh — Mini-shell en Python
Projet semestriel « Systèmes d'Exploitation » — UIR / ESIN

opsh lit une commande, la découpe, puis la lance avec les vrais appels système
du noyau, exposés en Python par le module `os` :

    os.fork()     crée un processus fils (copie du shell)
    os.execvp()   remplace le programme du fils par la commande demandée
    os.waitpid()  le père attend la fin du fils (sinon : zombie)
    os.pipe()     crée un tube entre deux processus (pour ->)
    os.dup2()     redirige un descripteur (0 = stdin, 1 = stdout, 2 = stderr)

Le fichier est organisé en 6 parties :
    PARTIE 1  Constantes (builtins, alias)
    PARTIE 2  Découpage du texte en instructions et lecture de if / for / while
    PARTIE 3  Découpage d'une commande en mots + expansion ($VAR, $(...))
    PARTIE 4  Exécution : builtins, fork/exec, pipes, redirections, arrière-plan
    PARTIE 5  Builtins (go, quit, path, say, info, past, osinfo, export)
    PARTIE 6  Boucle interactive (REPL), mode script, signaux
"""

import glob
import os
import signal
import sys

try:
    import readline     # historique (flèches haut/bas) et complétion (Tab)
except ImportError:
    readline = None


# =============================================================================
# PARTIE 1 — CONSTANTES
# =============================================================================

PROMPT = "opsh> "
PROMPT_SUITE = "> "     # quand un bloc if/for/while ou un guillemet n'est pas fermé

# Table "Alias" du sujet : ces commandes sont de VRAIS programmes externes.
# opsh remplace juste le nom, puis les lance avec fork + exec.
ALIAS = {
    "list": "ls",
    "show": "cat",
    "copy": "cp",
    "move": "mv",
    "del": "rm",
    "newdir": "mkdir",
    "newfile": "touch",
}


class Incomplet(Exception):
    """Le texte n'est pas fini (guillemet ouvert, 'if' sans 'fi'...)."""


class ErreurSyntaxe(Exception):
    """La commande est mal écrite."""


class Quitter(Exception):
    """Levée par le builtin 'quit' pour arrêter le shell."""
    def __init__(self, code):
        super().__init__()
        self.code = code


# =============================================================================
# PARTIE 2 — INSTRUCTIONS ET STRUCTURES DE CONTRÔLE (if / for / while)
# =============================================================================

def fin_parenthese(texte, i):
    """texte[i] est une '(' : renvoie l'indice juste après la ')' qui la ferme."""
    profondeur = 0
    while i < len(texte):
        if texte[i] == "(":
            profondeur += 1
        elif texte[i] == ")":
            profondeur -= 1
            if profondeur == 0:
                return i + 1
        i += 1
    raise Incomplet()


def couper_instructions(texte):
    """Coupe le texte sur les ';' et les retours à la ligne, SAUF à l'intérieur
    des guillemets ou d'un $( ). Supprime aussi les commentaires (# ...).

    "say 'a;b' ; path"  ->  ["say 'a;b'", "path"]
    """
    instructions = []
    courant = ""
    guillemet = None            # caractère de guillemet ouvert : ' " ou `
    i = 0
    while i < len(texte):
        c = texte[i]
        if guillemet:                                   # dans des guillemets
            courant += c
            if c == guillemet:
                guillemet = None
        elif c in "'\"`":                               # ouverture de guillemets
            guillemet = c
            courant += c
        elif texte.startswith("$(", i):                 # $( ... ) : on le garde entier
            fin = fin_parenthese(texte, i + 1)
            courant += texte[i:fin]
            i = fin
            continue
        elif c == "#" and (courant == "" or courant[-1] in " \t"):
            fin = texte.find("\n", i)                   # commentaire : on saute la ligne
            i = len(texte) if fin == -1 else fin
            continue
        elif c in ";\n":                                # fin d'instruction
            instructions.append(courant.strip())
            courant = ""
        elif c == "&":                                  # "sleep 5 & say hi" : & termine
            instructions.append(courant.strip() + " &")  # aussi l'instruction
            courant = ""
        else:
            courant += c
        i += 1
    if guillemet:
        raise Incomplet()
    instructions.append(courant.strip())

    # "then say oui" est coupé en "then" + "say oui" (pareil pour if, while, else, do)
    resultat = []
    for ins in instructions:
        while ins:
            mot, _, reste = ins.partition(" ")
            if mot in ("if", "while", "then", "else", "do"):
                resultat.append(mot)
                ins = reste.strip()
            else:
                resultat.append(ins)
                ins = ""
    return resultat


def attendre(instructions, pos, mot):
    """Vérifie que l'instruction n° pos est bien le mot-clé attendu."""
    if pos >= len(instructions):
        raise Incomplet()               # le bloc continue peut-être à la ligne suivante
    if instructions[pos] != mot:
        raise ErreurSyntaxe("« %s » attendu" % mot)
    return pos + 1


def lire_bloc(instructions, pos, fins):
    """Construit l'arbre du programme, jusqu'à rencontrer un mot de `fins`.

    Chaque nœud de l'arbre est un tuple :
        ("cmd", "say hello")
        ("if", condition, bloc_alors, bloc_sinon)
        ("while", condition, corps)
        ("for", variable, "mots à parcourir", corps)
    """
    arbre = []
    while pos < len(instructions):
        ins = instructions[pos]
        mot = ins.split()[0]
        if mot in fins:
            return arbre, pos

        if mot == "if":
            condition, pos = lire_bloc(instructions, pos + 1, ("then",))
            pos = attendre(instructions, pos, "then")
            alors, pos = lire_bloc(instructions, pos, ("else", "fi"))
            sinon = []
            if instructions[pos] == "else":
                sinon, pos = lire_bloc(instructions, pos + 1, ("fi",))
            pos = attendre(instructions, pos, "fi")
            arbre.append(("if", condition, alors, sinon))

        elif mot == "while":
            condition, pos = lire_bloc(instructions, pos + 1, ("do",))
            pos = attendre(instructions, pos, "do")
            corps, pos = lire_bloc(instructions, pos, ("done",))
            pos = attendre(instructions, pos, "done")
            arbre.append(("while", condition, corps))

        elif mot == "for":                              # for VAR in MOTS
            morceaux = ins.split(None, 3)
            if len(morceaux) < 3 or morceaux[2] != "in":
                raise ErreurSyntaxe("syntaxe : for VAR in MOTS; do ...; done")
            pos = attendre(instructions, pos + 1, "do")
            corps, pos = lire_bloc(instructions, pos, ("done",))
            pos = attendre(instructions, pos, "done")
            mots = morceaux[3] if len(morceaux) > 3 else ""
            arbre.append(("for", morceaux[1], mots, corps))

        elif mot in ("then", "else", "fi", "do", "done"):
            raise ErreurSyntaxe("« %s » inattendu" % mot)

        else:                                           # commande normale
            arbre.append(("cmd", ins))
            pos += 1

    if fins:                    # on a atteint la fin du texte sans trouver fi/done
        raise Incomplet()
    return arbre, pos


def analyser(texte):
    """Texte complet -> arbre exécutable."""
    arbre, _ = lire_bloc(couper_instructions(texte), 0, ())
    return arbre


# =============================================================================
# LE SHELL
# =============================================================================

class Shell:

    def __init__(self):
        self.variables = {}          # variables du shell (non exportées)
        self.code = 0                # code de retour de la dernière commande : $?
        self.dernier_fond = ""       # PID du dernier processus lancé avec & : $!
        self.arguments = ["opsh"]    # $0 $1 $2 ... (mode script)
        self.en_fond = {}            # PID -> commande, pour les processus lancés avec &
        self.termines = []           # processus de fond terminés, à annoncer
        self.interactif = False      # vrai quand on tape les commandes au clavier
        self.builtins = {
            "go": self.b_go,
            "quit": self.b_quit,
            "path": self.b_path,
            "say": self.b_say,
            "info": self.b_info,
            "past": self.b_past,
            "osinfo": self.b_osinfo,
            "export": self.b_export,
        }
        # SIGCHLD : le noyau prévient le shell quand un fils se termine.
        signal.signal(signal.SIGCHLD, self.sur_sigchld)
        # Ctrl-Z ne doit pas suspendre le shell.
        signal.signal(signal.SIGTSTP, signal.SIG_IGN)

    # =========================================================================
    # PARTIE 3 — DÉCOUPAGE D'UNE COMMANDE EN MOTS + EXPANSION
    # =========================================================================

    def valeur(self, nom):
        """Valeur de $nom : variables spéciales, du shell, puis d'environnement."""
        if nom == "?":
            return str(self.code)
        if nom == "!":
            return str(self.dernier_fond)
        if nom == "$":
            return str(os.getpid())
        if nom == "#":
            return str(len(self.arguments) - 1)
        if nom.isdigit():
            n = int(nom)
            return self.arguments[n] if n < len(self.arguments) else ""
        if nom in self.variables:
            return self.variables[nom]
        return os.environ.get(nom, "")

    def expansion(self, texte, i):
        """texte[i] == '$'. Renvoie (texte remplacé, position après l'expansion)."""
        if texte.startswith("$(", i):                         # $(commande)
            fin = fin_parenthese(texte, i + 1)
            return self.substitution(texte[i + 2:fin - 1]), fin
        if texte.startswith("${", i):                         # ${VAR}
            fin = texte.find("}", i)
            if fin == -1:
                raise ErreurSyntaxe("« } » manquant")
            return self.valeur(texte[i + 2:fin]), fin + 1
        if i + 1 < len(texte) and texte[i + 1] in "?!$#0123456789":
            return self.valeur(texte[i + 1]), i + 2           # $? $! $$ $# $1
        fin = i + 1
        while fin < len(texte) and (texte[fin].isalnum() or texte[fin] == "_"):
            fin += 1
        if fin == i + 1:
            return "$", i + 1                                 # un $ tout seul
        return self.valeur(texte[i + 1:fin]), fin             # $VAR

    def substitution(self, commande):
        """$(commande) ou `commande` : on lance la commande dans un FILS dont la
        sortie (fd 1) est un tube ; le père lit le tube pour récupérer le texte."""
        lecture, ecriture = os.pipe()
        sys.stdout.flush()
        pid = os.fork()
        if pid == 0:                                  # FILS
            os.close(lecture)
            os.dup2(ecriture, 1)                      # sa sortie va dans le tube
            os.close(ecriture)
            signal.signal(signal.SIGCHLD, signal.SIG_DFL)
            self.interactif = False
            try:
                self.executer_texte(commande)
            except Quitter as q:
                self.code = q.code
            finally:                                  # le fils ne doit JAMAIS revenir dans le shell
                sys.stdout.flush()
                os._exit(self.code)
        os.close(ecriture)                            # PÈRE
        sortie = b""
        while True:
            bloc = os.read(lecture, 4096)
            if not bloc:                              # fin : le fils a fermé le tube
                break
            sortie += bloc
        os.close(lecture)
        _, statut = os.waitpid(pid, 0)
        self.code = code_retour(statut)
        return sortie.decode("utf-8", "replace").rstrip("\n")

    def decouper(self, texte):
        """Découpe UNE commande en mots, en faisant les expansions.

        say "a  b" $HOME 'x$y' > f.txt   ->   ["say", "a  b", "/home/ali", "x$y", (">",), "f.txt"]

        Les opérateurs ->  >  >>  <  2>  &  sont rendus sous forme de tuple,
        pour les distinguer des mots normaux.
        """
        mots = []
        mot = ""
        guillemets = False          # le mot contient des guillemets
        joker = False               # le mot contient * ou ? (à développer avec glob)

        def finir_mot():
            nonlocal mot, guillemets, joker
            if mot or guillemets:
                fichiers = sorted(glob.glob(mot)) if joker else []
                mots.extend(fichiers or [mot])     # *.txt -> a.txt b.txt
            mot, guillemets, joker = "", False, False

        i = 0
        while i < len(texte):
            c = texte[i]
            if c in " \t":                                   # espace : fin du mot
                finir_mot()
                i += 1
            elif c == "'":                                   # 'texte' : aucune expansion
                fin = texte.find("'", i + 1)
                if fin == -1:
                    raise Incomplet()
                mot += texte[i + 1:fin]
                guillemets = True
                i = fin + 1
            elif c == '"':                                   # "texte" : $ est développé
                guillemets = True
                i += 1
                while i < len(texte) and texte[i] != '"':
                    if texte[i] == "$":
                        valeur, i = self.expansion(texte, i)
                        mot += valeur
                    elif texte[i] == "\\" and i + 1 < len(texte) and texte[i + 1] in '"\\$':
                        mot += texte[i + 1]                 # \" \\ \$ -> caractère seul
                        i += 2
                    else:
                        mot += texte[i]
                        i += 1
                if i >= len(texte):
                    raise Incomplet()
                i += 1
            elif c == "\\" and i + 1 < len(texte):          # \x : x littéral
                mot += texte[i + 1]
                i += 2
            elif c == "$" or c == "`":                      # $VAR  ${VAR}  $(...)  `...`
                if c == "`":
                    fin = texte.find("`", i + 1)
                    if fin == -1:
                        raise Incomplet()
                    valeur, i = self.substitution(texte[i + 1:fin]), fin + 1
                else:
                    valeur, i = self.expansion(texte, i)
                if "=" in mot and not mots:                 # X=$(...) : on garde un seul mot
                    mot += valeur
                else:                                       # sinon découpage sur les espaces
                    morceaux = valeur.split()
                    for k, m in enumerate(morceaux):
                        if k > 0:
                            finir_mot()
                        mot += m
            elif texte.startswith("->", i):                  # PIPE d'opsh
                finir_mot()
                mots.append(("->",))
                i += 2
            elif c == "|":
                raise ErreurSyntaxe("le pipe d'opsh est « -> » et non « | »")
            elif c in "<>&":
                if c == ">" and mot == "2" and not guillemets:
                    mot = ""
                    op = "2>"                               # redirection des erreurs
                else:
                    finir_mot()
                    op = c
                if texte.startswith(">>", i) and op == ">":
                    op = ">>"
                    i += 1
                mots.append((op,))
                i += 1
            else:
                if c == "~" and mot == "" and not guillemets:
                    c = os.path.expanduser("~")             # ~ -> dossier personnel
                if c in "*?":
                    joker = True
                mot += c
                i += 1
        finir_mot()
        return mots

    # =========================================================================
    # PARTIE 4 — EXÉCUTION
    # =========================================================================

    def executer_texte(self, texte):
        """Analyse puis exécute un texte (une ligne, un bloc, un script entier)."""
        try:
            arbre = analyser(texte)
        except (Incomplet, ErreurSyntaxe) as e:
            print("opsh: erreur de syntaxe %s" % (e or "(texte incomplet)"), file=sys.stderr)
            self.code = 2
            return
        self.executer_arbre(arbre)

    def executer_arbre(self, arbre):
        """Parcourt l'arbre. Une condition est VRAIE si son code de retour vaut 0."""
        for noeud in arbre:
            if noeud[0] == "cmd":
                self.executer_commande(noeud[1])
            elif noeud[0] == "if":
                _, condition, alors, sinon = noeud
                self.executer_arbre(condition)
                self.executer_arbre(alors if self.code == 0 else sinon)
            elif noeud[0] == "while":
                _, condition, corps = noeud
                self.executer_arbre(condition)
                while self.code == 0:
                    self.executer_arbre(corps)
                    self.executer_arbre(condition)
                self.code = 0
            elif noeud[0] == "for":
                _, variable, texte_mots, corps = noeud
                for valeur in self.decouper(texte_mots):
                    self.variables[variable] = valeur
                    self.executer_arbre(corps)

    def executer_commande(self, texte):
        """Exécute une instruction : un pipeline, éventuellement suivi de &."""
        try:
            mots = self.decouper(texte)
        except (Incomplet, ErreurSyntaxe) as e:
            print("opsh: erreur de syntaxe %s" % (e or "(guillemet non fermé)"), file=sys.stderr)
            self.code = 2
            return
        if not mots:
            return

        fond = mots[-1] == ("&",)                 # "sleep 10 &" -> arrière-plan
        if fond:
            mots.pop()

        # Découpage du pipeline sur "->" : chaque commande = (argv, redirections)
        commandes = [([], [])]
        k = 0
        while k < len(mots):
            m = mots[k]
            if m == ("->",):
                commandes.append(([], []))
            elif isinstance(m, tuple):            # > >> < 2> suivi du nom de fichier
                if m[0] == "&" or k + 1 >= len(mots) or isinstance(mots[k + 1], tuple):
                    print("opsh: erreur de syntaxe près de « %s »" % m[0], file=sys.stderr)
                    self.code = 2
                    return
                commandes[-1][1].append((m[0], mots[k + 1]))
                k += 1
            else:
                commandes[-1][0].append(m)
            k += 1
        if any(not argv for argv, _ in commandes):
            print("opsh: commande vide", file=sys.stderr)
            self.code = 2
            return

        # Traduction des alias : list -> ls, show -> cat...
        for argv, _ in commandes:
            if argv[0] in ALIAS:
                argv[0] = ALIAS[argv[0]]

        argv, redirections = commandes[0]

        # Cas 1 : affectation  X=valeur  (variable du shell)
        if len(commandes) == 1 and all("=" in a and a.split("=")[0].isidentifier()
                                       for a in argv):
            for a in argv:
                nom, valeur = a.split("=", 1)
                if nom in os.environ:
                    os.environ[nom] = valeur      # variable exportée : on met à jour l'env
                else:
                    self.variables[nom] = valeur
            self.code = 0
            return

        # Cas 2 : builtin seul -> exécuté DANS le shell, sans fork.
        # Obligatoire pour go : un chdir() fait dans un fils ne changerait que le fils.
        if len(commandes) == 1 and not fond and argv[0] in self.builtins:
            self.builtin_dans_shell(argv, redirections)
            return

        # Cas 3 : programme externe ou pipeline -> fork + exec
        self.lancer(commandes, fond, texte.strip())

    def builtin_dans_shell(self, argv, redirections):
        """Lance un builtin dans le shell. S'il y a une redirection (say hi > f),
        on sauvegarde stdin/stdout/stderr, on redirige, puis on remet comme avant."""
        sys.stdout.flush()
        sauvegarde = [os.dup(0), os.dup(1), os.dup(2)]
        try:
            rediriger(redirections)
            self.code = self.builtins[argv[0]](argv[1:])
        except OSError as e:
            print("opsh: %s : %s" % (e.filename, e.strerror), file=sys.stderr)
            self.code = 1
        finally:
            sys.stdout.flush()
            for fd in (0, 1, 2):
                os.dup2(sauvegarde[fd], fd)       # on remet les vrais 0, 1, 2
                os.close(sauvegarde[fd])

    def lancer(self, commandes, fond, texte):
        """LE CŒUR DU SHELL : pipe + fork + dup2 + execvp + waitpid.

        Pour  a -> b -> c  on crée 2 tubes :   a --tube0--> b --tube1--> c
        """
        n = len(commandes)
        tubes = [os.pipe() for _ in range(n - 1)]       # chaque tube = (lecture, écriture)
        pids = []
        sys.stdout.flush()                              # sinon le texte en attente serait copié dans le fils

        for i, (argv, redirections) in enumerate(commandes):
            pid = os.fork()
            if pid == 0:
                # ---------------- PROCESSUS FILS ----------------
                # Ctrl-C : le fils au premier plan doit mourir (comportement par défaut),
                # mais un fils en arrière-plan doit l'ignorer.
                signal.signal(signal.SIGINT, signal.SIG_IGN if fond else signal.SIG_DFL)
                signal.signal(signal.SIGCHLD, signal.SIG_DFL)
                if i > 0:
                    os.dup2(tubes[i - 1][0], 0)         # stdin  = sortie du tube précédent
                if i < n - 1:
                    os.dup2(tubes[i][1], 1)             # stdout = entrée du tube suivant
                for lecture, ecriture in tubes:         # on ferme TOUS les tubes, sinon
                    os.close(lecture)                   # le lecteur n'aurait jamais la fin (EOF)
                    os.close(ecriture)
                try:
                    rediriger(redirections)             # > >> < 2>
                except OSError as e:
                    print("opsh: %s : %s" % (e.filename, e.strerror), file=sys.stderr)
                    os._exit(1)
                if argv[0] in self.builtins:            # builtin dans un pipeline : osinfo -> wc
                    try:
                        code = self.builtins[argv[0]](argv[1:])
                    except Quitter as q:
                        code = q.code
                    sys.stdout.flush()
                    os._exit(code)
                try:
                    os.execvp(argv[0], argv)            # remplace le fils par le programme
                except FileNotFoundError:               # on n'arrive ici que si exec échoue
                    print("opsh: %s : commande introuvable" % argv[0], file=sys.stderr)
                    os._exit(127)
                except PermissionError:
                    print("opsh: %s : permission refusée" % argv[0], file=sys.stderr)
                    os._exit(126)
            pids.append(pid)                            # ---------------- PÈRE ----------------

        for lecture, ecriture in tubes:                 # le père n'utilise pas les tubes
            os.close(lecture)
            os.close(ecriture)

        if fond:                                        # arrière-plan : on n'attend pas
            for pid in pids:
                self.en_fond[pid] = texte
            self.dernier_fond = pids[-1]
            if self.interactif:
                print("[%d] %s" % (pids[-1], texte))
            self.code = 0
            return

        # Premier plan : on attend chaque fils. Pendant l'attente, le shell ignore
        # Ctrl-C : seul le fils est tué, le shell continue.
        ancien = signal.signal(signal.SIGINT, signal.SIG_IGN)
        try:
            for pid in pids:
                _, statut = os.waitpid(pid, 0)
                self.code = code_retour(statut)         # le code du DERNIER compte
        finally:
            signal.signal(signal.SIGINT, ancien)
        if self.code == 130:                            # 128 + 2 : tué par Ctrl-C
            print()

    def sur_sigchld(self, signum, frame):
        """Appelée par le noyau (signal SIGCHLD) quand un fils se termine.
        On récupère les processus d'arrière-plan avec waitpid -> pas de zombie.
        WNOHANG = ne pas bloquer si le processus n'est pas encore fini."""
        for pid in list(self.en_fond):
            try:
                fini, _ = os.waitpid(pid, os.WNOHANG)
            except ChildProcessError:
                fini = pid
            if fini:
                self.termines.append((pid, self.en_fond.pop(pid)))

    # =========================================================================
    # PARTIE 5 — BUILTINS
    # =========================================================================

    def b_go(self, args):
        """go [dossier]  (cd) : change le dossier courant DU SHELL."""
        cible = args[0] if args else os.path.expanduser("~")
        try:
            os.chdir(cible)
        except OSError as e:
            print("opsh: go : %s : %s" % (cible, e.strerror), file=sys.stderr)
            return 1
        os.environ["PWD"] = os.getcwd()
        return 0

    def b_quit(self, args):
        """quit [code]  (exit)."""
        raise Quitter(int(args[0]) if args and args[0].isdigit() else self.code)

    def b_path(self, args):
        """path  (pwd)."""
        print(os.getcwd())
        return 0

    def b_say(self, args):
        """say texte  (echo)."""
        print(" ".join(args))
        return 0

    def b_info(self, args):
        """info  (help)."""
        print("opsh — mini-shell Python (UIR/ESIN)\n"
              "Builtins : go (cd), quit (exit), path (pwd), say (echo), info (help),\n"
              "           past (history), osinfo, export\n"
              "Alias    : list (ls), show (cat), copy (cp), move (mv), del (rm),\n"
              "           newdir (mkdir), newfile (touch)\n"
              "Pipe     : cmd1 -> cmd2        Redirections : > >> < 2>\n"
              "Fond     : cmd &               Variables    : $VAR ${VAR} $? $! export\n"
              "Substitution : $(cmd) `cmd`    Scripts      : opsh fichier.opsh (if/for/while)")
        return 0

    def b_past(self, args):
        """past  (history) : liste des commandes déjà tapées."""
        if readline:
            for k in range(1, readline.get_current_history_length() + 1):
                print("%4d  %s" % (k, readline.get_history_item(k)))
        return 0

    def b_osinfo(self, args):
        print("Systèmes d'Exploitation -- UIR/ESIN")
        return 0

    def b_export(self, args):
        """export NOM=valeur : met la variable dans l'ENVIRONNEMENT, qui est copié
        dans chaque processus fils. Sans export, seul le shell la connaît."""
        for a in args:
            nom, _, valeur = a.partition("=")
            if "=" not in a:
                valeur = self.variables.get(nom, os.environ.get(nom, ""))
            self.variables.pop(nom, None)
            os.environ[nom] = valeur
        return 0

    # =========================================================================
    # PARTIE 6 — BOUCLE INTERACTIVE (REPL)
    # =========================================================================

    def repl(self):
        """Read - Eval - Print - Loop : lire, exécuter, recommencer."""
        self.interactif = True
        historique = os.path.expanduser("~/.opsh_history")
        if readline:
            try:
                readline.read_history_file(historique)
            except OSError:
                pass
            readline.set_completer(completer)
            readline.set_completer_delims(" \t;<>")
            readline.parse_and_bind("tab: complete")

        opshrc = os.path.expanduser("~/.opshrc")    # configuration au démarrage
        if os.path.isfile(opshrc):
            with open(opshrc, encoding="utf-8") as f:
                self.executer_texte(f.read())

        tampon = ""                    # texte d'un bloc if/for/while pas encore fermé
        try:
            while True:
                for pid, commande in self.termines:          # jobs de fond finis
                    print("[%d] Terminé : %s" % (pid, commande))
                self.termines.clear()
                try:
                    ligne = input(PROMPT_SUITE if tampon else PROMPT)     # READ
                except EOFError:                              # Ctrl-D
                    print()
                    break
                except KeyboardInterrupt:                     # Ctrl-C pendant la saisie
                    print()
                    tampon = ""
                    continue
                texte = tampon + ligne
                try:
                    analyser(texte)                           # le bloc est-il complet ?
                except Incomplet:
                    tampon = texte + "\n"                     # non : on lit la suite
                    continue
                except ErreurSyntaxe:
                    pass                                      # executer_texte l'affichera
                tampon = ""
                try:
                    self.executer_texte(texte)                # EVAL
                except KeyboardInterrupt:                     # Ctrl-C pendant une boucle
                    print()
                    self.code = 130
        except Quitter as q:
            self.code = q.code
        if readline:
            try:
                readline.write_history_file(historique)
            except OSError:
                pass
        return self.code


# =============================================================================
# FONCTIONS UTILITAIRES
# =============================================================================

def rediriger(redirections):
    """Branche les fichiers sur les descripteurs 0/1/2 avec dup2.
        >  : fd 1 vers le fichier (vidé)      >> : fd 1 vers le fichier (ajout)
        <  : fd 0 depuis le fichier           2> : fd 2 (erreurs) vers le fichier
    """
    for op, fichier in redirections:
        if op == "<":
            fd = os.open(fichier, os.O_RDONLY)
            os.dup2(fd, 0)
        elif op == ">>":
            fd = os.open(fichier, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
            os.dup2(fd, 1)
        else:                                           # > ou 2>
            fd = os.open(fichier, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
            os.dup2(fd, 2 if op == "2>" else 1)
        os.close(fd)                                    # 0/1/2 suffisent, on ferme l'original


def code_retour(statut):
    """Statut brut de waitpid -> code façon bash (128 + n° du signal si tué)."""
    code = os.waitstatus_to_exitcode(statut)
    return 128 - code if code < 0 else code


def completer(debut, numero):
    """Complétion par Tab : noms de commandes pour le 1er mot, fichiers ensuite."""
    if readline.get_begidx() == 0:
        noms = list(ALIAS) + ["go", "quit", "path", "say", "info", "past", "osinfo", "export"]
        for dossier in os.environ.get("PATH", "").split(":"):
            if os.path.isdir(dossier):
                noms += os.listdir(dossier)
        choix = sorted(set(n for n in noms if n.startswith(debut)))
    else:
        choix = sorted(f + ("/" if os.path.isdir(f) else "") for f in glob.glob(debut + "*"))
    return choix[numero] if numero < len(choix) else None


def main():
    shell = Shell()
    if len(sys.argv) > 2 and sys.argv[1] == "-c":         # opsh -c "commandes"
        texte = sys.argv[2]
    elif len(sys.argv) > 1:                               # opsh script.opsh arg1 arg2
        shell.arguments = sys.argv[1:]
        try:
            with open(sys.argv[1], encoding="utf-8") as f:
                texte = f.read()
        except OSError as e:
            print("opsh: %s : %s" % (sys.argv[1], e.strerror), file=sys.stderr)
            return 127
    elif sys.stdin.isatty():                              # opsh  -> mode interactif
        return shell.repl()
    else:                                                 # commandes envoyées par un tube
        texte = sys.stdin.read()
    try:
        shell.executer_texte(texte)
    except Quitter as q:
        return q.code
    return shell.code


if __name__ == "__main__":
    sys.exit(main())
