# Sensibilité au coût d'une fraude non détectée

Décisions et seuils conservés comme dans le scénario de référence (`c_FN = 20`, `c_revue = 0,5`); seul le coefficient de coût est varié.

| Politique sur la zone grise | c_FN = 10 | c_FN = 20 | c_FN = 50 |
|---|---:|---:|---:|
| Tout vérifier | 4 695 | 7 585 | 16 255 |
| Tout bloquer | 5 673 | 8 563 | 17 233 |
| Arbitre à règles | 4 645 | 7 535 | 16 205 |

Cette analyse isole la sensibilité du coût à `c_FN`; elle ne réoptimise pas les seuils ni les décisions pour chaque valeur.
