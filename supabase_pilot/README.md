# BERAM-TEST — pilote V16 / Supabase

Ce pilote indépendant effectue des créations, lectures, modifications et suppressions sur `beram_test.articles_test`. Il ne se connecte ni à la base SQLite de BERAM64, ni aux données réelles. La branche `main` reste inchangée.

## 1. Activer le compte de test dans Supabase

Ouvrir [BERAM-TEST](https://supabase.com/dashboard/project/eetrcixodpqhgmfngrba). Le rôle PostgreSQL `beram_test_app` a été créé sans mot de passe, sans privilège administrateur, avec une politique RLS limitée à la table pilote. Dans **SQL Editor**, exécuter une seule fois après remplacement du texte fictif par un mot de passe aléatoire fort :

```sql
ALTER ROLE beram_test_app PASSWORD 'REMPLACER_PAR_UN_MOT_DE_PASSE_FORT';
```

Ne pas transmettre ni enregistrer le mot de passe dans le dépôt. Le conserver dans un gestionnaire de mots de passe. Ne pas utiliser le rôle `postgres` administrateur dans l'application. Dans **Connect**, choisir **Session pooler** et copier uniquement l'hôte indiqué. L'hôte exact dépend du cluster ; ne pas le deviner.

## 2. Déployer une application indépendante sur Streamlit Community Cloud

Créer une nouvelle application avec les paramètres suivants et choisir un accès privé / seuls les utilisateurs autorisés :

- Repository : `kamarta64/beram-construction-test`
- Branch : `v16-supabase-test`
- Main file path : `supabase_pilot/app.py`
- App URL : un nom distinct de la production, par exemple `beram64-supabase-test` s'il est disponible.

Dans **Advanced settings → Secrets**, ajouter (remplacer les deux valeurs fictives) :

```toml
[postgres]
host = "HOTE_DU_SESSION_POOLER"
port = 5432
user = "beram_test_app.eetrcixodpqhgmfngrba"
password = "MOT_DE_PASSE_DU_ROLE_DE_TEST"
```

Ne pas ajouter ces informations à GitHub. Les communications utilisent TLS ; pour la V16 finale, prévoir la vérification du certificat de serveur. L'application n'utilise pas les clés API publiques ou service_role de Supabase.

## 3. Valider le pilote

1. Vérifier la connexion et la présence de `TEST-001` (13,75 €).
2. Ajouter un article fictif avec une référence libre (par ex. `TEST-002`).
3. Modifier son prix et vérifier la valeur.
4. Depuis la gestion de l'application Streamlit, redémarrer l'application et vérifier que l'article et son prix sont conservés.
5. Supprimer l'article fictif et vérifier qu'il disparaît.

La validation du pilote ne suffit pas à valider l'ensemble de la migration SQLite → PostgreSQL : les fonctionnalités du chiffrage, des catalogues, des ouvrages, de la comptabilité, du stock et de la GED devront être testées séparément. Les pièces jointes seront migrées vers un stockage privé avant de mettre en service la V16.

Documentation : [Connexion PostgreSQL Supabase](https://supabase.com/docs/guides/database/connecting-to-postgres) · [Secrets Streamlit](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management).
