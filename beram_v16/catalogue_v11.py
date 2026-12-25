import csv, io, unicodedata, re
# Each line is a branch; comma-separated leaves share the same parent.
TREE='''Terrassement et assainissement|Terrassement|Sable,Gravier,Tout-venant,Terre végétale,Géotextile
Terrassement et assainissement|Drainage|Drains agricoles,Drains routiers,Raccords de drainage,Regards de drainage
Terrassement et assainissement|Eaux pluviales|Canalisations,Raccords,Regards,Caniveaux,Cuves de récupération
Terrassement et assainissement|Assainissement|Canalisations enterrées,Regards de visite,Fosses septiques,Accessoires
Gros œuvre et maçonnerie|Liants et mortiers|Ciment,Chaux,Mortier,Béton prêt à l'emploi,Mortier de réparation,Adjuvants
Gros œuvre et maçonnerie|Blocs de construction|Parpaings,Briques,Béton cellulaire,Pierres
Gros œuvre et maçonnerie|Blocs de construction|Parpaings|Creux,Pleins,Blocs d'angle,Blocs à bancher
Gros œuvre et maçonnerie|Ferraillage|Treillis soudés,Fers à béton,Chaînages,Armatures de semelles,Cales d'enrobage
Gros œuvre et maçonnerie|Coffrage|Planches,Panneaux,Tubes de coffrage,Accessoires
Gros œuvre et maçonnerie|Planchers|Poutrelles,Hourdis,Dalles
Gros œuvre et maçonnerie|Étanchéité des fondations|Enduits bitumineux,Membranes,Protection des soubassements
Charpente et construction bois|Bois de construction|Bastaings,Madriers,Chevrons,Liteaux,Tasseaux,Poteaux
Charpente et construction bois|Panneaux bois|OSB,Contreplaqué,MDF,Aggloméré
Charpente et construction bois|Charpente|Pannes,Fermes,Fermettes
Charpente et construction bois|Connecteurs bois|Sabots,Équerres,Platines,Pieds de poteaux
Charpente et construction bois|Protection du bois|Traitements préventifs,Traitements curatifs,Produits de protection
Couverture et zinguerie|Couverture|Tuiles,Ardoises,Bac acier,Shingles,Plaques polycarbonate
Couverture et zinguerie|Étanchéité de toiture|Écrans sous-toiture,Membranes EPDM,Membranes bitumineuses,Résines
Couverture et zinguerie|Gouttières|PVC,Aluminium,Zinc,Accessoires
Couverture et zinguerie|Descentes pluviales|Tubes,Coudes,Colliers,Raccords
Couverture et zinguerie|Accessoires de toiture|Faîtages,Solins,Rives,Ventilation de toiture
Isolation thermique et acoustique|Isolation minérale|Laine de verre,Laine de roche
Isolation thermique et acoustique|Isolation synthétique|Polystyrène expansé,Polystyrène extrudé,Polyuréthane
Isolation thermique et acoustique|Isolation biosourcée|Fibre de bois,Ouate de cellulose,Chanvre,Liège
Isolation thermique et acoustique|Isolation acoustique|Panneaux acoustiques,Sous-couches,Bandes résilientes
Isolation thermique et acoustique|Accessoires|Pare-vapeur,Frein-vapeur,Adhésifs,Fixations
Cloisons doublages et plafonds|Plaques de plâtre|Standard,Hydrofuge,Phonique,Coupe-feu,Haute dureté
Cloisons doublages et plafonds|Ossatures métalliques|Rails,Montants,Fourrures,Suspentes,Éclisses
Cloisons doublages et plafonds|Cloisons alternatives|Carreaux de plâtre,Panneaux ciment
Cloisons doublages et plafonds|Joints et finitions|Bandes à joint,Enduits à joint,Cornières
Cloisons doublages et plafonds|Faux plafonds|Dalles,Ossatures,Trappes de visite
Menuiseries et serrurerie|Menuiseries extérieures|Fenêtres,Portes-fenêtres,Baies vitrées,Portes d'entrée,Portes de garage
Menuiseries et serrurerie|Menuiseries intérieures|Blocs-portes,Portes coulissantes,Portes de placard,Verrières
Menuiseries et serrurerie|Volets et stores|Volets roulants,Volets battants,Motorisations,Stores
Menuiseries et serrurerie|Quincaillerie de menuiserie|Poignées,Charnières,Paumelles,Serrures,Coulisses
Menuiseries et serrurerie|Étanchéité des menuiseries|Joints,Compribandes,Mousses expansives
Plomberie|Alimentation en eau|Multicouche,PER,Cuivre,Polyéthylène,Flexibles
Plomberie|Alimentation en eau|Multicouche|Tubes,Raccords
Plomberie|Alimentation en eau|Multicouche|Raccords|Coudes,Tés,Manchons,Réductions,Sorties de cloison
Plomberie|Alimentation en eau|PER|Tubes,Raccords
Plomberie|Alimentation en eau|Cuivre|Tubes,Raccords
Plomberie|Raccords filetés|Mamelons,Manchons,Coudes,Tés,Réductions,Bouchons,Raccords unions,Raccords excentrés
Plomberie|Distribution|Nourrices,Collecteurs,Vannes,Clapets anti-retour,Réducteurs de pression,Filtres
Plomberie|Évacuation|Tubes PVC,Raccords PVC,Siphons,Bondes,Pipes WC
Plomberie|Évacuation|Raccords PVC|Coudes,Culottes,Tés,Manchons,Réductions,Tampons de visite
Plomberie|Robinetterie|Mitigeurs,Mélangeurs,Robinets extérieurs,Robinets d'arrêt
Plomberie|Étanchéité des raccords|Joints fibre,Joints caoutchouc,Joints toriques,Filasse,Rubans PTFE,Résines d'étanchéité
Plomberie|Fixations et accessoires|Colliers,Gaines,Isolants de tuyauterie,Rosaces
Électricité|Tableaux électriques|Coffrets,Disjoncteurs,Interrupteurs différentiels,Contacteurs,Télérupteurs,Parafoudres
Électricité|Câblage|Fils électriques,Câbles électriques,Gaines ICTA,Gaines TPC,Goulottes
Électricité|Appareillage|Interrupteurs,Prises électriques,Prises RJ45,Prises TV,Variateurs
Électricité|Appareillage|Interrupteurs|Simple,Double,Va-et-vient,Boutons-poussoirs
Électricité|Connexions|Bornes de connexion,Dominos,Boîtes de dérivation,Boîtes d'encastrement
Électricité|Éclairage|Spots,Plafonniers,Appliques,Rubans LED,Ampoules,Éclairage extérieur
Électricité|Mise à la terre|Piquets,Conducteurs,Barrettes de coupure
Électricité|Électricité extérieure|Coffrets étanches,Prises étanches,Connectiques étanches
Chauffage ventilation et climatisation|Chauffage|Radiateurs électriques,Radiateurs à eau,Sèche-serviettes,Planchers chauffants,Pompes à chaleur
Chauffage ventilation et climatisation|Accessoires de chauffage|Robinets thermostatiques,Purgeurs,Circulateurs,Raccords
Chauffage ventilation et climatisation|Eau chaude sanitaire|Chauffe-eau électriques,Chauffe-eau thermodynamiques,Groupes de sécurité,Accessoires
Chauffage ventilation et climatisation|Ventilation|VMC simple flux,VMC double flux,Gaines,Bouches d'extraction,Entrées d'air,Extracteurs
Chauffage ventilation et climatisation|Climatisation|Unités intérieures,Unités extérieures,Supports,Accessoires
Sanitaires et salles de bain|WC|WC à poser,WC suspendus,Bâti-supports,Mécanismes de chasse,Abattants
Sanitaires et salles de bain|Douches|Receveurs,Parois,Colonnes de douche,Caniveaux,Accessoires
Sanitaires et salles de bain|Baignoires|Baignoires classiques,Baignoires îlot,Accessoires
Sanitaires et salles de bain|Meubles de salle de bain|Meubles vasques,Vasques,Lavabos,Colonnes,Miroirs
Sanitaires et salles de bain|Étanchéité des pièces humides|Systèmes sous carrelage,Bandes d'étanchéité,Membranes,Angles d'étanchéité
Revêtements de sols et murs|Carrelage|Grès cérame,Faïence,Mosaïque,Pierre naturelle,Carrelage extérieur
Revêtements de sols et murs|Produits de pose|Colles à carrelage,Primaires,Ragréages,Mortiers de jointoiement,Systèmes de nivellement
Revêtements de sols et murs|Parquets|Massif,Contrecollé,Stratifié
Revêtements de sols et murs|Sols souples|PVC,Vinyle,LVT,Linoléum
Revêtements de sols et murs|Revêtements muraux|Papier peint,Toile de verre,Lambris,Panneaux décoratifs
Revêtements de sols et murs|Finitions|Plinthes,Barres de seuil,Profilés,Sous-couches
Peinture et décoration|Préparation des supports|Enduits de rebouchage,Enduits de lissage,Primaires,Sous-couches
Peinture et décoration|Peintures intérieures|Murs,Plafonds,Bois,Métal
Peinture et décoration|Peintures extérieures|Façades,Bois,Métal,Sols
Peinture et décoration|Protection et finition|Lasures,Vernis,Saturateurs,Huiles,Vitrificateurs
Peinture et décoration|Consommables de peinture|Rubans de masquage,Bâches,Manchons,Diluants
Cuisine et aménagement intérieur|Meubles de cuisine|Meubles bas,Meubles hauts,Colonnes,Façades
Cuisine et aménagement intérieur|Plans de travail,Crédences,Éviers,Robinetterie de cuisine,Accessoires d'ameublement
Cuisine et aménagement intérieur|Électroménager|Fours,Plaques de cuisson,Hottes,Réfrigérateurs,Lave-vaisselle
Cuisine et aménagement intérieur|Dressings et rangements|Caissons,Tablettes,Tringles,Portes
Quincaillerie et fixation|Visserie|Vis à bois,Vis à métaux,Vis à béton,Vis à plaque de plâtre,Vis de terrasse
Quincaillerie et fixation|Boulonnerie|Boulons,Écrous,Rondelles,Tiges filetées
Quincaillerie et fixation|Chevilles|Nylon,Métalliques,Corps creux,Béton,Béton cellulaire
Quincaillerie et fixation|Ancrages|Goujons,Scellements chimiques,Tamis,Platines
Quincaillerie et fixation|Clouterie|Pointes,Clous,Agrafes
Quincaillerie et fixation|Quincaillerie générale|Équerres,Crochets,Anneaux,Chaînes,Câbles
Colles mastics et produits chimiques|Mastics|Silicone sanitaire,Silicone neutre,Acrylique,Polyuréthane,MS polymère
Colles mastics et produits chimiques|Colles|Bois,PVC,Métal,Montage,Époxy
Colles mastics et produits chimiques|Mousses expansives,Lubrifiants et dégrippants,Produits de nettoyage,Décapants,Traitements hydrofuges,Produits de réparation
Façades et bardages|Enduits de façade,Crépis,Parements,Isolation thermique extérieure,Profilés de finition,Accessoires de fixation
Façades et bardages|Bardages|Bois,Composite,PVC,Métal
Aménagements extérieurs|Terrasses|Lames bois,Lames composites,Dalles,Plots,Lambourdes
Aménagements extérieurs|Allées et cours|Pavés,Graviers décoratifs,Bordures,Stabilisation de gravier
Aménagements extérieurs|Clôtures|Grillage souple,Panneaux rigides,Poteaux,Occultants,Soubassements
Aménagements extérieurs|Portails et portillons|Battants,Coulissants,Motorisations,Accessoires
Aménagements extérieurs|Soutènement|Gabions,Blocs de soutènement,Traverses
Aménagements extérieurs|Constructions extérieures|Abris de jardin,Pergolas,Carports,Auvents
Jardin et arrosage|Végétaux|Arbres,Arbustes,Fruitiers,Plantes grimpantes,Plantes ornementales
Jardin et arrosage|Terre et substrats|Terreaux,Compost,Amendements
Jardin et arrosage|Paillage|Organique,Minéral
Jardin et arrosage|Arrosage|Tuyaux,Raccords,Goutte-à-goutte,Arroseurs,Programmateurs
Jardin et arrosage|Récupération d'eau|Cuves,Pompes,Filtres,Raccords
Jardin et arrosage|Accessoires de jardin|Pots,Jardinières,Tuteurs,Bordures
Domotique sécurité et énergie|Vidéosurveillance|Caméras filaires,Caméras sans fil,Enregistreurs,Accessoires
Domotique sécurité et énergie|Alarmes|Centrales,Détecteurs,Sirènes
Domotique sécurité et énergie|Domotique|Relais connectés,Capteurs,Passerelles,Commandes
Domotique sécurité et énergie|Énergie solaire|Panneaux photovoltaïques,Régulateurs,Batteries,Onduleurs,Connectiques
Domotique sécurité et énergie|Alimentation de secours|Onduleurs UPS,Batteries,Alimentations
Consommables d'outillage|Perçage|Forets bois,Forets métal,Forets béton,Scies cloches
Consommables d'outillage|Découpe|Disques diamant,Disques métal,Lames de scie,Lames de cutter
Consommables d'outillage|Ponçage|Disques abrasifs,Bandes abrasives,Feuilles abrasives
Consommables d'outillage|Vissage|Embouts,Douilles
Consommables d'outillage|Autres consommables'''
TOOLS='''Électroportatif|Perceuses,Visseuses,Perforateurs,Meuleuses,Scies,Ponceuses
Outillage à main|Marteaux,Tournevis,Pinces,Clés,Cutters,Scies
Plomberie|Coupe-tubes,Pinces à sertir,Clés sanitaires,Ébavureurs
Électricité|Multimètres,Testeurs,Pinces à dénuder,Tire-fils
Maçonnerie|Truelles,Taloches,Bétonnières,Malaxeurs
Carrelage|Coupe-carreaux,Ventouses,Peignes,Croisillons réutilisables
Peinture|Pistolets,Stations de peinture,Mélangeurs
Mesure et traçage|Mètres,Lasers,Niveaux,Équerres,Télémètres
Jardin|Tondeuses,Débroussailleuses,Taille-haies,Tronçonneuses
Nettoyage|Aspirateurs de chantier,Nettoyeurs haute pression
Accès et travail en hauteur|Échelles,Escabeaux,Échafaudages
Manutention|Brouettes,Diables,Chariots,Lève-plaques
Protection individuelle|Casques,Lunettes,Chaussures,Protections auditives
Alimentation électrique|Rallonges,Enrouleurs,Chargeurs,Groupes électrogènes
Rangement|Servantes,Coffrets,Mallettes,Établis'''
def branches(tree):
    for line in tree.splitlines():
        parts=line.split('|')
        for leaf in parts[-1].split(','): yield parts[:-1]+[leaf]
def ensure(con, parts):
    parent=None
    for name in parts:
        row=con.execute('SELECT id FROM article_categories WHERE parent_id IS ? AND nom=? COLLATE NOCASE',(parent,name)).fetchone()
        parent=row[0] if row else con.execute('INSERT INTO article_categories(nom,parent_id) VALUES(?,?)',(name,parent)).lastrowid
    return parent
def init(con):
    if not con.execute("SELECT 1 FROM catalogue_meta WHERE cle='migration11'").fetchone():
        for p in branches(TREE): ensure(con,p)
        con.execute("INSERT INTO catalogue_meta VALUES('migration11')")
def normalized(s):
    return ' '.join(re.findall(r'[a-z0-9]+',unicodedata.normalize('NFKD',str(s).lower()).encode('ascii','ignore').decode()))
def suggest(text, paths):
    words=set(normalized(text).split()); scores=[]
    for i,p in paths.items():
        leaf=normalized(p.split(' / ')[-1]); tokens={w.rstrip('s') for w in leaf.split() if len(w)>2}; wset={w.rstrip('s') for w in words}
        if tokens and tokens <= wset and leaf not in ('accessoires','bois','metal','simple','double','standard','raccords','tubes'):
            score=len(tokens)*3+len(set(normalized(p).split()) & words); scores.append((score,i))
    scores.sort(reverse=True)
    return scores[0][1] if scores and (len(scores)==1 or scores[0][0]>scores[1][0]) else None
TEMPLATES={'raccord':'Diamètre,Filetage,Matière,Mâle/femelle,Type de raccordement','visserie':'Diamètre,Longueur,Empreinte,Matière,Traitement','disjoncteur':'Intensité,Nombre de pôles,Courbe,Pouvoir de coupure','carrelage':'Longueur,Largeur,Épaisseur,Finition,Surface par carton','isolation':'Épaisseur,Résistance thermique,Conductivité,Surface','peinture':'Contenance,Teinte RAL,Finition,Rendement','bois de construction':'Section,Longueur,Essence,Classe d’emploi','tubes pvc':'Diamètre,Longueur,Épaisseur','cheville':'Diamètre,Longueur,Support,Charge admissible déclarée'}
def fields(path):
    return list(dict.fromkeys(f for k,v in TEMPLATES.items() if k in normalized(path) for f in v.split(',')))

def tools_paths():
    return [' / '.join(p) for p in branches(TOOLS)]

def export_paths(paths):
    out=io.StringIO(); w=csv.writer(out,delimiter=';'); w.writerow(['Chemin']); w.writerows([[p] for p in sorted(paths.values())]); return out.getvalue().encode('utf-8-sig')
