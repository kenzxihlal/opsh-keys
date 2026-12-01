# Démo de soutenance (à taper dans opsh)

## Démo demandée par le sujet

```
./opsh
opsh> list
opsh> go ..
opsh> path
opsh> say hello > f.txt
opsh> show f.txt
opsh> show f.txt -> wc -l
opsh> sleep 10 &
opsh> ps
opsh> osinfo
```

## Si le prof demande plus

```
opsh> say $HOME $$                    # variables
opsh> export COULEUR=bleu
opsh> sh -c 'echo $COULEUR'           # variable exportée -> visible par le fils
opsh> false
opsh> say $?                          # code de retour -> 1
opsh> say "je suis dans $(path)"      # substitution de commande
opsh> show < f.txt -> tr a-z A-Z >> maj.txt
opsh> ls /inexistant 2> err.txt
opsh> for i in 1 2 3; do say tour $i; done
opsh> sleep 100                       # puis Ctrl-C : sleep meurt, le shell survit
opsh> past                            # historique
opsh> quit
./opsh exemples/script.opsh Ali Sara  # mode script
```
