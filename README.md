# BERAM Construction — V15.2

Cette version fait évoluer la base articles et le module stock.

## Principales nouveautés

- Article générique séparé des offres fournisseurs.
- Plusieurs fournisseurs possibles pour un même type d’article.
- Référence, désignation et prix propres à chaque fournisseur.
- Sélection automatique, lors du chiffrage, de l’offre active au prix unitaire le plus bas.
- Reprise automatique des anciens fournisseurs et prix dans la nouvelle table des offres.
- Association facultative d’un matériau de stock à une référence article générique.
- Association modifiable après création du matériau.
- Les lignes déjà enregistrées dans les anciens chiffrages conservent leur prix historique.
- Les nouvelles lignes et les nouveaux composants d’ouvrages utilisent le meilleur tarif disponible au moment de leur insertion.

## Mise à jour

1. Fermer l’ancienne application avec `Ctrl + C`.
2. Extraire cette archive dans un nouveau dossier.
3. Copier `chiffrage.db` et le dossier `pieces_jointes` depuis l’ancienne version.
4. Lancer `lancer_application.bat`.

La migration de la base est automatique et ne supprime pas les données existantes.

## Version 10
Sauvegarder chiffrage.db et pieces_jointes avant migration. Copier ces éléments dans le nouveau dossier. Administration > Catégories d’articles pour gérer les branches ; Articles > Catalogue enrichi pour classification, photos, liens, favoris, caractéristiques, équivalents et historique. Les photos sont stockées dans pieces_jointes/photos_articles. Les identifiants existants sont conservés. Les caractéristiques sont libres par article. Les liens externes ne téléchargent pas automatiquement les images. Tests SQLite et syntaxe réalisés ; interface Streamlit non testée ici.

## V11
Initialisation unique du référentiel de catégories, suggestions de classement à valider, reclassement en masse, fusion simple, import/export CSV, modèles de caractéristiques et classification distincte des outils. Sauvegarder la base et les pièces jointes avant migration. Les suggestions ne modifient rien sans validation.

## V12 — BERAM Construction
Thème vert forêt, navigation groupée, projet actif partagé, tableau de bord financier et galerie filtrée paginée. Les modules métier V11 sont conservés. Le projet actif est sélectionné dans le menu latéral. Les graphiques de comparaison excluent les imprévus par métier (non ventilés). Aucun changement de schéma spécifique V12.


## V13
Thème ERP bleu nuit. Depuis le catalogue enrichi, la galerie ou Stock > Matériaux, création liée et mouvements rapides. Les photos sont copiées indépendamment. Le prix de valorisation de la fiche existante reste inchangé lors des entrées rapides. Sauvegarder la base et les pièces jointes avant mise à jour.

## V14 — Correction des formulaires et référentiels

### Articles
- Dans **Articles > Ajouter / Modifier**, sélectionnez d'abord le corps de métier, puis la catégorie principale et ses sous-catégories successives. La famille et le lien vers la catégorie sont renseignés ensemble lors de l'enregistrement. Arrêtez la sélection au niveau voulu.
- Le bouton « Utiliser cette catégorie » applique la suggestion de classement ; vérifiez-la avant d'enregistrer.
- Les unités et marques sont sélectionnables. Une marque ou un fournisseur peut également être créé à la volée (choisissez « Nouveau nom… », puis renseignez le champ prévu).
- Les caractéristiques techniques s'affichent selon la catégorie et ses modèles. Les caractéristiques existantes sont conservées.
- Laissez la référence interne vide pour générer une référence ART-xxxxxx. Les références historiques sont conservées.
- Les articles similaires déclenchent un avertissement ; une variante distincte reste possible avec confirmation. Un premier tarif fournisseur peut être renseigné lors de la création.
- **Chiffrage > Ajouter un article > Créer un nouvel article** utilise le même formulaire en fenêtre modale. Après validation, l'article est sélectionné pour le chiffrage. Les offres actives continuent d'être comparées au prix unitaire HT le plus bas.
- Les anciennes fiches sans classement ne sont reclassées automatiquement que si leur famille correspond sans ambiguïté à une catégorie racine. Sinon, choisissez une catégorie au moment de la modification.

### Administration
- **Référentiels** : gérez les unités, les marques, les fournisseurs et les caractéristiques techniques additionnelles par catégorie.
- **Emplacements** : créez un dépôt puis ses zones, étagères ou bacs au moyen de l'emplacement parent. Un code et une description sont facultatifs. Vous pouvez renommer ou déplacer une branche ; le stock courant suit le changement, mais son historique reste inchangé.
- Les emplacements historiques sont récupérés automatiquement comme racines, sans deviner leur hiérarchie. Les emplacements occupés ou possédant des enfants ne peuvent pas être supprimés.

### Stock
Les formulaires de stock et d'inventaire proposent les emplacements du référentiel. Pour déplacer un stock non nul, utilisez **Stock > Mouvements > Transfert**. Une quantité partielle crée deux mouvements liés et alimente une fiche à destination (créée si nécessaire). La valorisation de destination est pondérée pour préserver le total transféré. Un outil sérialisé doit être transféré intégralement et conserve sa fiche. Les photos ne sont pas dupliquées automatiquement lors d'un transfert. Les mouvements historiques ne sont pas réécrits.

### Installation / mise à jour depuis V13
1. Fermez l'ancienne application (Ctrl+C dans le terminal).
2. Sauvegardez le fichier chiffrage.db et le dossier pieces_jointes de l'ancienne version, hors du dossier de l'application.
3. Extrayez l'archive V14 dans un nouveau dossier.
4. Si vous avez des données existantes, copiez chiffrage.db et le contenu du dossier pieces_jointes dans le nouveau dossier chiffrage_construction (au niveau de app.py). Ne copiez pas le dossier .venv.
5. Double-cliquez sur lancer_application.bat. Vérifiez le numéro V14 dans l'interface et les données de vos projets. La migration est automatique.
6. Si vous devez revenir à V13, utilisez la sauvegarde V13 et non la base migrée.

Tests réalisés avec Streamlit 1.68 : création, modification et création rapide depuis le chiffrage, catégories en cascade, caractéristiques conditionnelles, navigation des modules, migration d'une base générée sous V13, conservation des identifiants, création de tarif, détection de doublons, transferts partiels et outils sérialisés. Les tests sont effectués sur des bases de test isolées, pas sur votre base locale Windows. Le thème ERP bleu de la V13 est conservé.

## V15 — Refonte du catalogue

### Structure et migration
- Un **article générique** représente une nature de produit, avec catégorie et corps de métier. Il comporte un code GEN-xxxxxx et une ou plusieurs variantes.
- Un **produit / variante** conserve son identifiant historique dans la table articles et possède une référence interne unique ART-xxxxxx, une marque, un modèle, une référence fabricant, les dimensions et les caractéristiques. La catégorie et le corps de métier sont hérités du générique. Les anciennes références restent consultables.
- Une **offre fournisseur** est associée à un produit précis. Le nouveau lien avec le référentiel fournisseurs écarte les fournisseurs désactivés et les noms historiques non identifiés (NC, xx, etc.). Les prix nuls/non renseignés ne sont pas utilisés pour le choix automatique. Un prix de secours provenant de l'ancienne fiche article n'est plus utilisé dans le catalogue.
- Tous les articles existants deviennent des produits distincts. Les noms identiques (sans tenir compte de la casse) dans une même catégorie et un même corps de métier sont regroupés sous un générique. Aucun produit n'est fusionné automatiquement. La base initiale de 138 produits et 138 offres forme ainsi 102 génériques. La migration ne suppose pas que ces données sont complètes ni que les anciens tarifs sont encore valables.
- Les identifiants historiques, les anciennes références, les offres, les lignes budgétaires, les ouvrages, les liens stock et les documents sont conservés. Une sauvegarde SQLite supplémentaire est générée dans sauvegardes/ avant la migration d'une base existante. Il faut néanmoins sauvegarder la base ET les pièces jointes à l'extérieur de l'application.

### Utilisation
1. Catalogue articles > Articles génériques : consulter et créer un générique, reclasser ses produits, modifier le libellé et le corps de métier.
2. Produits / variantes : sélectionner un générique existant ou en créer un, renseigner la variante avec ses caractéristiques et sa référence fabricant. Créer, modifier, archiver ou dupliquer (la copie est inactive, sans offres, documents ni stock).
3. Tarifs fournisseurs : choisir le produit précis, ajouter/modifier/désactiver les offres. Le meilleur tarif valable est calculé par produit. La date de prix est modifiable. Un tarif à zéro est considéré comme non renseigné.
4. Qualité et rapprochements : filtrer/exporter les anomalies, comparer les fiches sous un générique, rapprocher une fiche d'un produit de référence UNIQUEMENT après vérification de leur identité, de leurs caractéristiques et de leur conditionnement. Les unités, dimensions, marques, modèles et références fabricant incompatibles bloquent le rapprochement. Les offres des fiches rapprochées sont comparées ensemble ; les fiches sources sont archivées et leurs identifiants et liens historiques ne sont pas déplacés. Annuler un rapprochement réactive la fiche séparée, sans modifier la base de coûts historiques. Les fiches de stock restent physiquement distinctes avec leur identifiant ; le catalogue montre le stock des fiches rapprochées et invite à utiliser le module stock si plusieurs fiches occupent le même emplacement.
5. Les anciennes références Excel potentiellement inversées sont proposées à validation ; la correction conserve les textes d'origine dans les champs source. Les catégories anciennes restent en place et doivent être affinées via Administration > Catégories d'articles (suggestions ou reclassement en masse) ou la fiche du générique.

### Chiffrages et ouvrages
Le choix automatique du meilleur tarif ne concerne que les offres valables d'un même produit. Une création rapide utilise le formulaire générique/produit. Une ligne produit sans tarif doit être chiffrée manuellement ou confirmée explicitement à prix nul. Les prix inscrits dans les anciens chiffrages ne sont pas actualisés. Lors de l'insertion d'un ouvrage, les tarifs disponibles dans la même unité sont affichés avant personnalisation ; les prix personnalisés sont ensuite conservés. Les prix de modèle sans offre valide sont signalés et restent à vérifier.

### Périmètre
Cette version prépare mais n'implémente pas encore les conversions de conditionnements, les comparaisons par quantité d'achat, les tarifs à validité limitée, les multi-corps de métier ni les nouveaux modules achats/réservations. Ne regroupez pas des offres au conditionnement différent en supposant qu'elles sont comparables. Les marques et références fabricant non présentes dans le fichier historique doivent être complétées après vérification, pas inventées.

### Installer depuis la V14
Fermez l'ancien Streamlit (Ctrl+C), sauvegardez chiffrage.db et pieces_jointes, extrayez la V15 dans un dossier distinct et copiez-y ces deux éléments au même niveau que app.py. Ne copiez pas .venv. Lancez lancer_application.bat et vérifiez le bandeau V15 puis la présence de vos projets. Pour revenir à la V14, utilisez la base et les pièces jointes sauvegardées AVANT migration, pas la base V15.

### Vérifications réalisées
Streamlit 1.68 : démarrage, navigation (articles, catégories, référentiels, ouvrages, stock, chiffrage, GED, comptabilité, rapports), création en cascade d'un générique/produit/tarif, modification, création rapide dans le chiffrage, refus d'un prix manquant et saisie d'un tarif manuel. Migration d'une base générée avec la V14, enrichie de données de test : conservation à l'identique des anciennes colonnes et identifiants, des lignes budgétaires, offres, composants, stocks, mouvements, fiches et projets ; sauvegarde préalable vérifiée. Rapprochement de deux fiches, comparaison des offres, désactivation fournisseur, annulation du rapprochement, blocage des conditionnements incompatibles, duplication inactive, répétition de migration et contrôle des clés étrangères. Ces essais utilisent des bases isolées, et non les données de votre PC Windows.


## V15.2 — Navigation interactive dans les tableaux

- Cliquez sur une ligne (ou son sélecteur à gauche) pour afficher sa fiche de consultation ou de gestion, sans devoir la retrouver dans la liste déroulante. Les listes déroulantes restent disponibles comme mode de sélection alternatif.
- Catalogue : génériques, variantes, fiches produit, offres fournisseurs, documents techniques et catalogue enrichi ; raccourcis vers la fiche produit depuis les variantes et contrôles qualité.
- Projets : gestion sous la liste, sélection du projet actif et accès au chiffrage.
- Ouvrages : fiche, composition et modification des composants ; chiffrage : sélection de la ligne ou du groupe d’ouvrage, avec formulaire sous les tableaux par pièce.
- Stock : matériaux, outillage, alertes, emplacements, mouvements, inventaires ; sélection vers la fiche et ses justificatifs si disponibles.
- GED : liste des documents, versions et consultation du document choisi ; accès direct depuis les échéances et dernières modifications.
- Comptabilité : dépenses, règlements et fournisseurs ; référentiels, catégories, corps de métier et emplacements.
- Les tableaux de synthèse, historiques tarifaires, exports, comparaisons et éditeurs de données sans fiche à ouvrir restent en lecture seule ou conservent leur mode d’édition.

Aucun changement du schéma de base de données. Le clic seul ne modifie, ne règle ni ne supprime aucune donnée : il sélectionne l’identifiant stable de la ligne. Les boutons d’enregistrement existants restent nécessaires. Les tableaux changent d’identité lorsque les identifiants visibles ou leur ordre changent, afin d’éviter la sélection d’une mauvaise fiche après filtrage.

**Tests** : `python tests/test_navigation.py` (Streamlit AppTest, base SQLite temporaire ; aucun accès à la base de production). Les tests couvrent les clics simulés via le protocole de sélection Streamlit et les écrans. La validation visuelle dans le navigateur et le déploiement Streamlit Cloud restent à effectuer.

**Cloud** : avant de fusionner la branche sur `main`, exporter/sauvegarder les données et les pièces jointes de l’environnement déployé. Le stockage SQLite et les fichiers locaux de Streamlit Community Cloud ne sont pas garantis en cas de redéploiement. Aucun fichier de données n’est modifié par cette mise à jour.

## V15.1 — Classement des génériques et filtres du catalogue

### Classement des articles génériques
Dans Catalogue articles > Articles génériques > Créer ou Consulter / modifier, la section Catégorie et sous-catégories propose deux méthodes :
- **Par niveaux** : sélectionner la catégorie principale puis ses sous-catégories successives, sans limite prédéfinie. Choisir « Classer à ce niveau » pour arrêter le classement sur la branche courante.
- **Rechercher un chemin complet** : rechercher directement le nom ou le chemin de n'importe quelle catégorie dans la liste déroulante.

Le chemin retenu est affiché avant enregistrement. Les anciennes catégories racines sans sous-catégorie sont explicitement signalées. Si une sous-catégorie nécessaire n'existe pas, la créer dans Administration > Catégories d'articles, puis l'affecter au générique. Les produits et variantes héritent du classement du générique ; un reclassement volontaire synchronise leurs catégories. Aucun reclassement automatique des données V15 n'est effectué.

### Consultation et recherche
Le bloc commun Rechercher et filtrer le catalogue permet de combiner :
- Recherche textuelle (sans distinction de casse ni d'accent), par désignation, code générique, référence interne/fabricant/fournisseur, marque, modèle, description, catégorie ou fournisseur. Toutes les offres fournisseurs sont examinées, y compris les offres secondaires.
- Corps de métier.
- Catégorie principale et sous-catégories successives. Choisir une branche inclut tous ses descendants, ou choisir Non classés uniquement.
- Réinitialisation de tous les filtres.

Les listes ET les sélecteurs des onglets Articles génériques, Produits / variantes, Tarifs fournisseurs, Fiches techniques et Catalogue enrichi respectent cette recherche. La fiche du générique montre ses variantes filtrées et permet d'afficher les autres variantes sur demande. Le compteur indique le nombre de résultats et signale une recherche sans résultat. Le contrôle qualité et les rapprochements restent globaux, indépendants du filtre, pour éviter de masquer les doublons potentiels. La liste de produits permet en complément d'afficher les archivés ou les favoris. La recherche d'un générique à associer à un produit est filtrable séparément ; le générique actuel reste accessible en modification.

Les mêmes filtres par branche et texte ont été intégrés dans le choix d'un article du chiffrage, des ouvrages et du stock (création et mouvement rapide). La création rapide depuis le chiffrage réinitialise son filtre pour sélectionner automatiquement le nouvel article.

### Mise à jour V15 → V15.1
Fermez Streamlit, effectuez une sauvegarde externe du fichier chiffrage.db et du dossier pieces_jointes, décompressez l'archive V15.1 dans un nouveau dossier et copiez-y ces deux éléments, au niveau de app.py. Ne copiez pas .venv. Lancez lancer_application.bat. Le bandeau latéral affiche V15.1. Cette mise à jour n'ajoute pas de tables ni de champs au schéma V15 et ne modifie aucun classement automatiquement.

Tests Streamlit 1.69 : création à quatre niveaux, modification par chemin complet et par niveaux, héritage du classement, filtres cumulés, recherche accent-insensible et par offre secondaire, sélecteurs inter-onglets, aucun résultat, réinitialisation, chiffrage et création rapide, navigation des autres modules. Vérification sur une base V15 isolée : données, identifiants et clés étrangères conservés. Les tests ne portent pas sur la base personnelle installée sur le PC de Karim.
