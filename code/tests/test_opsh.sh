#!/bin/sh
# Tests automatiques d'opsh :  ./tests/test_opsh.sh
# Chaque test lance « opsh -c 'commande' » et compare la sortie avec le résultat attendu.

cd "$(dirname "$0")/.." || exit 1
OPSH_PY="$(pwd)/opsh.py"          # entre guillemets : le chemin peut contenir des espaces
TMP=$(mktemp -d)
cd "$TMP" || exit 1
ok=0; ko=0

verifier() {   # verifier "description" "commande opsh" "sortie attendue"
    obtenu=$(python3 "$OPSH_PY" -c "$2" 2>&1)
    if [ "$obtenu" = "$3" ]; then
        ok=$((ok + 1)); printf '  OK    %s\n' "$1"
    else
        ko=$((ko + 1)); printf '  ECHEC %s\n     attendu : [%s]\n     obtenu  : [%s]\n' "$1" "$3" "$obtenu"
    fi
}

echo "== Builtins =="
verifier "say"            'say hello world'               'hello world'
verifier "osinfo"         'osinfo'                        "Systèmes d'Exploitation -- UIR/ESIN"
verifier "go + path"      'go /tmp; path'                 '/tmp'
verifier "go erreur"      'go /nexistepas; say $?'        'opsh: go : /nexistepas : No such file or directory
1'
verifier "quit"           'quit 3; say jamais'            ''

echo "== Alias de la table =="
verifier "newfile + list" 'newfile x.txt; list x.txt'     'x.txt'
verifier "newdir + copy"  'newdir d; copy x.txt d; list d' 'x.txt'
verifier "move + del"     'move d/x.txt d/y.txt; list d; del -r d' 'y.txt'

echo "== Redirections =="
verifier ">  puis show"   'say hello > f.txt; show f.txt' 'hello'
verifier ">> ajout"       'say a > g; say b >> g; show g' 'a
b'
verifier "<  entrée"      'say abc > h; tr a-z A-Z < h'   'ABC'
verifier "2> erreurs"     'ls /nexistepas 2> e; wc -l < e' '1'

echo "== Pipes -> =="
verifier "show -> wc -l"  'say hello > f.txt; show f.txt -> wc -l' '1'
verifier "3 commandes"    'say c b a -> tr " " "\n" -> sort -> head -1' 'a'
verifier "builtin dans un pipe" 'osinfo -> wc -w'         '4'
verifier "| refusé"       'say a | wc'                    "opsh: erreur de syntaxe le pipe d'opsh est « -> » et non « | »"

echo "== Variables =="
verifier "\$VAR \${VAR}"  'X=42; say $X ${X}'             '42 42'
verifier "\$? succès"     'true; say $?'                  '0'
verifier "\$? échec"      'false; say $?'                 '1'
verifier "commande introuvable" 'blabla 2> /dev/null; say $?' '127'
verifier "export -> fils" 'export C=bleu; sh -c "echo \$C"' 'bleu'
verifier "sans export"    'D=rouge; sh -c "echo [\$D]"'   '[]'
verifier "guillemets"     "X=1; say '\$X' \"\$X\""        '$X 1'
verifier "\$! = PID du fond" 'sleep 0.1 &
if [ $! -gt 1 ]; then say ok; fi' 'ok'

echo "== Substitution =="
verifier "\$(...)"        'say "dossier=$(go /tmp; path)"' 'dossier=/tmp'
verifier "backticks"      'say `say abc -> tr a-z A-Z`'   'ABC'
verifier "imbriquée"      'say $(say $(say deep))'        'deep'

echo "== Arrière-plan =="
verifier "& n'attend pas" 'sleep 1 & say avant'           'avant'

echo "== Scripts =="
verifier "if / else"      'if [ 1 -eq 2 ]; then say oui; else say non; fi' 'non'
verifier "for"            'for i in 1 2 3; do say $i; done' '1
2
3'
verifier "for + *.c"      'newfile a.c b.c; for f in *.c; do say $f; done' 'a.c
b.c'
verifier "while"          'i=0; while [ $i -lt 3 ]; do say $i; i=$(expr $i + 1); done' '0
1
2'

cd / && rm -rf "$TMP"
echo
echo "Résultat : $ok réussi(s), $ko échec(s)"
[ "$ko" -eq 0 ]
