"""Quatre rapports au choix. Un même contenu est affiché à l'écran et exporté en PDF, Word et Excel.

Lecture seule. Un rapport est une liste de blocs :
('titre', texte) ('texte', texte) ('points', [textes]) ('chiffres', [(libellé, valeur, alerte)])
('barres', catégories, {série: valeurs}) ('table', Table) ('image', nom, chemin)
"""
import base64
import io
import re
import sqlite3
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import matplotlib
import pandas as pd
import streamlit as st
from matplotlib.figure import Figure

import photos_stock

SUIVI, CHIFFRAGE, DEPENSES, INVENTAIRE = 'Suivi du projet', 'Chiffrage', 'Dépenses et TVA', 'Inventaire du matériel'
EXPLICATIONS = {
    SUIVI: 'Pour piloter : budget, dépenses, écarts, factures à payer et points d’attention.',
    CHIFFRAGE: 'À remettre à un client ou à une banque : montants par métier et par pièce, TVA, détail et devis.',
    DEPENSES: 'Pour la comptabilité : journal des factures sur une période, TVA et fournisseurs.',
    INVENTAIRE: 'Pour l’assurance ou un contrôle : matériel par emplacement, avec photos.',
}
MARINE, BLEU, GRIS, CLAIR, ROUGE, ORANGE = '#13233F', '#1D4ED8', '#CBD5E1', '#EEF2F9', '#B91C1C', '#B45309'
ALERTES = ('Dépassement', 'En retard', 'Expiré')


@dataclass
class Table:
    nom: str
    colonnes: list  # [(titre, type, largeur)] ; types : t texte, e euros, x écart en euros, n nombre, p pourcentage, d date, s situation, i photo
    lignes: list
    totaux: list = field(default_factory=list)
    vide: str = 'Aucune donnée.'


@dataclass
class Rapport:
    titre: str
    sous_titre: str
    infos: list
    blocs: list
    fichier: str


# ---------- petites fonctions ----------
def net(v): return '' if v is None or (isinstance(v, float) and v != v) or v is pd.NA or v is pd.NaT else str(v).strip()
def num(v): return float(v) if net(v) else 0.0
def euros(v): return f'{num(v):,.2f} €'.replace(',', ' ').replace('.', ',')


def jour(v):
    if isinstance(v, date): return v
    try: return date.fromisoformat(net(v)[:10])
    except ValueError: return None


def quand(v): return v.strftime('%d/%m/%Y') if v else ''
def pluriel(n, mot, pl=None): return f"{n} {mot if n < 2 else pl or mot + 's'}"


def texte_cellule(v, t):
    if v is None or t == 'i': return ''
    if t in 'ex': return euros(v)
    if t == 'n': return f'{num(v):,.3f}'.rstrip('0').rstrip('.').replace(',', ' ').replace('.', ',')
    if t == 'p': return f'{num(v):.0f} %'
    if t == 'd': return quand(v)
    return net(v)


def en_alerte(v, t):
    if t == 'x': return v is not None and num(v) < -0.004
    return t == 's' and net(v).startswith(ALERTES)


def nom_fichier(*parties):
    s = unicodedata.normalize('NFKD', '_'.join(map(str, parties))).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', '_', s).strip('_')


def groupes(df, colonne, valeurs, inconnu='Non renseigné'):
    """{clé: [sommes]} trié par première somme décroissante."""
    res = {}
    for ligne in df.to_dict('records'):
        cumul = res.setdefault(net(ligne[colonne]) or inconnu, [0.0] * len(valeurs))
        for i, v in enumerate(valeurs): cumul[i] += num(ligne[v]) if isinstance(v, str) else v
    return dict(sorted(res.items(), key=lambda x: -x[1][0]))


def infos_projet(p):
    surface = num(p['surface'])
    return [('Projet', net(p['nom'])), ('Client', net(p['client'])), ('Commune', net(p['commune'])),
            ('Surface', texte_cellule(surface, 'n') + ' m²' if surface else 'Non renseignée')]


# ---------- contenu ----------
def suivi(qdf, resume, pid):
    p, synthese, detail, base, imprevus, total = resume(pid)
    auj = date.today()
    dep = qdf('SELECT * FROM depenses_reelles WHERE projet_id=? ORDER BY date_piece,id', (pid,))
    budget = {net(r.corps_metier) or 'Non renseigné': num(r.total_ht) for r in synthese.itertuples()} if not synthese.empty else {}
    reel = {k: v[0] for k, v in groupes(dep, 'corps_metier', ['montant_ht']).items()}
    lignes, depasses, sans_budget = [], [], 0.0
    for m in sorted(set(budget) | set(reel), key=lambda m: -max(budget.get(m, 0), reel.get(m, 0))):
        b, r = budget.get(m, 0), reel.get(m, 0)
        if b <= 0 and r:
            sans_budget += r
            lignes.append([m, None, r, None, None, 'Sans budget'])
            continue
        if r > b + 0.004: depasses.append((m, r - b))
        etat = 'Dépassement' if r > b + 0.004 else 'Aucune dépense' if not r else 'Dans le budget'
        lignes.append([m, b, r, b - r, r / b * 100 if b else None, etat])
    depense = sum(reel.values())
    compare = depense - sans_budget
    totaux = [['Métiers chiffrés', base, compare, base - compare, compare / base * 100 if base else None, '']]
    if imprevus: totaux.append([f"Imprévus ({texte_cellule(p['taux_imprevus'], 'n')} %)", imprevus, None, None, None, ''])
    totaux.append(['Budget avec imprévus', total, compare, total - compare, compare / total * 100 if total else None, ''])
    if sans_budget: totaux += [['Dépenses sans budget', None, sans_budget, None, None, ''], ['Total dépensé', None, depense, None, None, '']]

    a_payer, retard, du, partiels = [], 0.0, 0.0, 0
    for r in dep.to_dict('records'):
        if net(r['statut']) == 'Payé': continue
        e, ttc = jour(r['date_echeance']), num(r['montant_ttc'])
        du += ttc
        partiels += net(r['statut']) == 'Partiellement payé'
        if e and e < auj: retard += ttc
        etat = 'Sans échéance' if not e else f"En retard de {pluriel((auj - e).days, 'jour')}" if e < auj else 'À payer sous 30 jours' if e <= auj + timedelta(days=30) else 'À venir'
        a_payer.append([e, net(r['fournisseur']), net(r['reference']), net(r['libelle']), ttc, etat])
    a_payer.sort(key=lambda x: x[0] or date.max)
    n_retard = sum(x[5].startswith('En retard') for x in a_payer)

    mois, cumul, mensuel = {}, 0.0, []
    for r in dep.to_dict('records'):
        cle = net(r['date_piece'])[:7] or 'Sans date'
        mois[cle] = mois.get(cle, 0) + num(r['montant_ht'])
    for m in sorted(mois):
        cumul += mois[m]
        mensuel.append([f'{m[5:]}/{m[:4]}' if re.fullmatch(r'\d{4}-\d\d', m) else m, mois[m], cumul])

    docs = qdf("SELECT titre,type_document,date_echeance FROM ged_documents WHERE projet_id=? AND archive=0 AND date_echeance<>'' AND date_echeance<=? ORDER BY date_echeance",
               (pid, (auj + timedelta(days=30)).isoformat()))
    echeances = []
    for r in docs.itertuples():
        e = jour(r.date_echeance)
        echeances.append([e, net(r.titre), net(r.type_document), f"Expiré depuis {pluriel((auj - e).days, 'jour')}" if e and e < auj else 'À renouveler'])

    metiers = [net(x) for x in qdf('SELECT nom FROM corps_metiers ORDER BY nom').nom]
    oublies = [m for m in metiers if m not in budget]
    sans_prix = 0 if detail.empty else int((detail.prix_unitaire.fillna(0) <= 0).sum())
    points = [f'Dépassement de {euros(x)} HT sur {m}.' for m, x in depasses]
    if total and compare > total + 0.004: points.append(f'Le budget des métiers chiffrés, imprévus compris, est dépassé de {euros(compare - total)} HT.')
    if n_retard: points.append(f"{pluriel(n_retard, 'facture')} en retard, pour {euros(retard)} TTC.")
    if sans_budget: points.append(f'{euros(sans_budget)} HT dépensés sur des métiers sans budget.')
    if sans_prix: points.append(f"{pluriel(sans_prix, 'ligne')} de chiffrage sans prix : le budget est sous-estimé.")
    if echeances: points.append(f"{pluriel(len(echeances), 'document')} à échéance ou expiré{'s' if len(echeances) > 1 else ''}.")
    if partiels: points.append(f"{pluriel(partiels, 'facture partiellement payée', 'factures partiellement payées')} : BERAM ne connaît pas le montant déjà réglé et compte la facture entière dans le reste à payer.")
    if not budget: points.append('Aucun métier n’est chiffré : le budget ne peut pas encore être comparé aux dépenses.')
    elif oublies: points.append(f"Chiffrage partiel : {pluriel(len(metiers) - len(oublies), 'métier chiffré', 'métiers chiffrés')} sur {len(metiers)}. Sans budget : {', '.join(oublies)}.")

    surface = num(p['surface'])
    blocs = [('chiffres', [('Budget HT avec imprévus', euros(total), False), ('Dépensé HT', euros(depense), False),
                           ('Écart sur métiers chiffrés', euros(total - compare), total - compare < -0.004), ('Reste à payer TTC', euros(du), n_retard > 0)]),
             ('titre', 'Points d’attention'), ('points', points or ['Aucun point d’attention.']),
             ('titre', 'Budget et dépenses par métier'),
             ('table', Table('Budget et réalisé', [('Corps de métier', 't', 46), ('Budget HT', 'e', 27), ('Dépensé HT', 'e', 27), ('Écart', 'x', 27), ('Consommé', 'p', 20), ('Situation', 's', 32)],
                             lignes, totaux if lignes else [], 'Aucun montant enregistré.')),
             ('texte', 'Écart positif : reste disponible. Écart négatif : dépassement. Un métier sans budget n’entre pas dans l’écart.')]
    if lignes: blocs.append(('barres', [x[0] for x in lignes], {'Budget HT': [num(x[1]) for x in lignes], 'Dépensé HT': [num(x[2]) for x in lignes]}))
    if surface and total: blocs.append(('texte', f'Budget HT par m² : {euros(total / surface)}. Dépensé HT par m² : {euros(depense / surface)}.'))
    blocs += [('titre', 'Factures à payer'),
              ('table', Table('Factures à payer', [('Échéance', 'd', 20), ('Fournisseur', 't', 36), ('Référence', 't', 25), ('Libellé', 't', 42), ('Montant TTC', 'e', 25), ('Situation', 's', 31)],
                              a_payer, [[None, 'Total', '', '', du, '']] if a_payer else [], 'Aucune facture à payer.')),
              ('titre', 'Dépenses par mois'),
              ('table', Table('Dépenses par mois', [('Mois', 't', 40), ('Dépensé HT', 'e', 45), ('Cumul HT', 'e', 45)], mensuel, [], 'Aucune dépense enregistrée.')),
              ('titre', 'Documents à échéance'),
              ('table', Table('Documents à échéance', [('Échéance', 'd', 24), ('Document', 't', 80), ('Type', 't', 35), ('Situation', 's', 40)], echeances, [], 'Aucun document expiré ou à renouveler dans les 30 jours.'))]
    return Rapport('Suivi du projet', net(p['nom']), infos_projet(p), blocs, nom_fichier('suivi', p['nom'], auj))


def chiffrage(qdf, resume, pid, tva=None, avec_detail=True, avec_devis=True, avec_fiches=False):
    p, synthese, detail, base, imprevus, total = resume(pid)
    surface, taux = num(p['surface']), texte_cellule(p['taux_imprevus'], 'n')
    chiffres = [('Sous-total HT', euros(base), False), (f'Imprévus ({taux} %)', euros(imprevus), False), ('Total HT', euros(total), False)]
    resume_lignes = [['Sous-total HT', base], [f'Imprévus ({taux} %)', imprevus], ['Total HT', total]]
    if tva is not None:
        chiffres.append(('Total TTC', euros(total * (1 + tva / 100)), False))
        resume_lignes += [[f"TVA ({texte_cellule(tva, 'n')} %)", total * tva / 100], ['Total TTC', total * (1 + tva / 100)]]
    elif surface: chiffres.append(('Coût HT par m²', euros(total / surface), False))
    if surface:
        resume_lignes.append(['Coût HT par m²', total / surface])
        if tva is not None: resume_lignes.append(['Coût TTC par m²', total * (1 + tva / 100) / surface])
    part = lambda v: v / base * 100 if base else None
    metiers = groupes(detail, 'corps_metier', ['total_ht']) if not detail.empty else {}
    pieces = groupes(detail, 'zone', ['total_ht']) if not detail.empty else {}
    blocs = [('chiffres', chiffres)]
    if net(p['commentaire']): blocs.append(('texte', f"Commentaire : {net(p['commentaire'])}"))
    blocs += [('titre', 'Récapitulatif'), ('table', Table('Récapitulatif', [('Montant', 't', 90), ('Valeur', 'e', 45)], resume_lignes))]
    if tva is not None: blocs.append(('texte', f"TVA estimée au taux unique de {texte_cellule(tva, 'n')} %, appliqué à tout le chiffrage."))
    vide = 'Aucune ligne de chiffrage.'
    blocs += [('titre', 'Par corps de métier'),
              ('table', Table('Par métier', [('Corps de métier', 't', 90), ('Montant HT', 'e', 40), ('Part', 'p', 20)], [[m, v[0], part(v[0])] for m, v in metiers.items()], [['Sous-total HT', base, 100 if base else None]] if metiers else [], vide))]
    if metiers: blocs.append(('barres', list(metiers), {'Montant HT': [v[0] for v in metiers.values()]}))
    blocs += [('titre', 'Par pièce ou zone'),
              ('table', Table('Par pièce', [('Pièce ou zone', 't', 90), ('Montant HT', 'e', 40), ('Part', 'p', 20)], [[m, v[0], part(v[0])] for m, v in pieces.items()], [['Sous-total HT', base, 100 if base else None]] if pieces else [], vide))]
    if avec_detail:
        blocs.append(('titre', 'Détail du chiffrage'))
        if not metiers: blocs.append(('texte', vide))
        lignes = detail.to_dict('records')
        for m, v in metiers.items():
            blocs.append(('table', Table(m, [('Désignation', 't', 62), ('Pièce', 't', 24), ('Quantité', 'n', 17), ('Unité', 't', 15), ('PU HT', 'e', 23), ('Coef.', 'n', 13), ('Total HT', 'e', 26)],
                [[net(r['libelle']) + (f" (réf. {net(r['reference'])})" if net(r['reference']) else ''), net(r['zone']), num(r['quantite']), net(r['unite']), num(r['prix_unitaire']), num(r['coefficient']), num(r['total_ht'])]
                 for r in lignes if (net(r['corps_metier']) or 'Non renseigné') == m], [['Total ' + m, '', None, '', None, None, v[0]]])))
    if avec_devis:
        devis = qdf('SELECT objet,fournisseur,reference,zone,montant_ht FROM devis_externes WHERE projet_id=? ORDER BY id', (pid,))
        if not devis.empty:
            blocs += [('titre', 'Devis externes'), ('texte', 'Ces montants sont déjà compris dans le chiffrage.'),
                      ('table', Table('Devis externes', [('Objet', 't', 58), ('Fournisseur', 't', 40), ('Référence', 't', 28), ('Pièce', 't', 26), ('Montant HT', 'e', 28)],
                                      [[net(r.objet), net(r.fournisseur), net(r.reference), net(r.zone), num(r.montant_ht)] for r in devis.itertuples()], [['Total', '', '', '', sum(map(num, devis.montant_ht))]]))]
    if avec_fiches:
        images = [f for f in fiches(qdf, detail) if not f[1].lower().endswith('.pdf')]
        if images: blocs += [('titre', 'Fiches techniques')] + [('image', nom, chemin) for nom, chemin in images]
    return Rapport('Chiffrage', net(p['nom']), infos_projet(p), blocs, nom_fichier('chiffrage', p['nom'], date.today()))


def fiches(qdf, detail):
    ids = [] if detail.empty else [int(x) for x in detail.article_id.dropna().unique()]
    if not ids: return []
    marques = ','.join('?' * len(ids))
    df = qdf(f'''SELECT af.nom_fichier,af.chemin,a.article FROM article_fiches af JOIN articles a ON a.id=af.article_id WHERE af.article_id IN
        (SELECT id FROM v15_produits_lies WHERE produit_id IN (SELECT produit_id FROM v15_produits_lies WHERE id IN ({marques}))) ORDER BY af.id''', ids)
    return [(f'{net(r.article)} : {net(r.nom_fichier)}', net(r.chemin)) for r in df.itertuples()]


def depenses(qdf, pid, nom_projet, debut, fin):
    clause, params = ('d.projet_id=? AND ', [pid]) if pid else ('', [])
    df = qdf(f"SELECT d.*,p.nom AS projet FROM depenses_reelles d LEFT JOIN projets p ON p.id=d.projet_id WHERE {clause}substr(d.date_piece,1,10)>=? AND substr(d.date_piece,1,10)<=? ORDER BY d.date_piece,d.id",
             params + [debut.isoformat(), fin.isoformat()])
    r = df.to_dict('records')
    somme = lambda c, l=None: sum(num(x[c]) for x in (r if l is None else l))
    ht, tva, ttc = somme('montant_ht'), somme('montant_tva'), somme('montant_ttc')
    solde = somme('montant_ttc', [x for x in r if net(x['statut']) != 'Payé'])
    ecarts = [x for x in r if abs(num(x['montant_ht']) + num(x['montant_tva']) - num(x['montant_ttc'])) > 0.02 or abs(num(x['montant_ht']) * num(x['taux_tva']) / 100 - num(x['montant_tva'])) > 0.02]
    vus, doubles = set(), set()
    for x in r:
        cle = (net(x['fournisseur']).lower(), net(x['reference']).lower())
        if cle[1] and cle in vus: doubles.add(f"{net(x['fournisseur'])} {net(x['reference'])}".strip())
        vus.add(cle)
    points = []
    sans_piece = sum(not net(x['chemin_justificatif']) for x in r)
    if sans_piece: points.append(f"{pluriel(sans_piece, 'dépense')} sans justificatif joint.")
    if ecarts: points.append('Montants de TVA à vérifier : ' + ', '.join(net(x['reference']) or net(x['libelle']) or f"n° {x['id']}" for x in ecarts) + '.')
    if doubles: points.append('Même fournisseur et même référence saisis plusieurs fois : ' + ', '.join(sorted(doubles)) + '.')
    par_taux = {}
    for x in r:
        c = par_taux.setdefault(num(x['taux_tva']), [0, 0.0, 0.0, 0.0])
        for i, v in enumerate((1, num(x['montant_ht']), num(x['montant_tva']), num(x['montant_ttc']))): c[i] += v
    total = [len(r), ht, tva, ttc]
    par = lambda col: [[k, int(v[3]), v[0], v[1], v[2]] for k, v in groupes(df, col, ['montant_ht', 'montant_tva', 'montant_ttc', 1]).items()]
    cols = lambda t: [(t, 't', 62), ('Factures', 'n', 20), ('HT', 'e', 32), ('TVA', 'e', 32), ('TTC', 'e', 32)]
    vide, fin_table = 'Aucune dépense sur cette période.', [['Total', *total]] if r else []
    blocs = [('chiffres', [('Total HT', euros(ht), False), ('TVA', euros(tva), False), ('Total TTC', euros(ttc), False), ('Reste à payer TTC', euros(solde), False)])]
    if r: blocs += [('titre', 'Contrôles'), ('points', points or ['Aucune anomalie relevée.'])]
    blocs += [('titre', 'Par taux de TVA'), ('table', Table('Par taux de TVA', cols('Taux'), [[f"{texte_cellule(k, 'n')} %", *v] for k, v in sorted(par_taux.items(), reverse=True)], fin_table, vide)),
              ('titre', 'Par fournisseur'), ('table', Table('Par fournisseur', cols('Fournisseur'), par('fournisseur'), fin_table, vide)),
              ('titre', 'Par corps de métier'), ('table', Table('Par métier', cols('Corps de métier'), par('corps_metier'), fin_table, vide))]
    if not pid: blocs += [('titre', 'Par projet'), ('table', Table('Par projet', cols('Projet'), par('projet'), fin_table, vide))]
    entete = [('Date', 'd', 18), ('Fournisseur', 't', 30), ('Référence', 't', 22), ('Libellé', 't', 35), ('HT', 'e', 22), ('TVA', 'e', 19), ('TTC', 'e', 22), ('Statut', 't', 20)]
    blocs += [('titre', 'Journal des dépenses'), ('table', Table('Journal', entete, [[jour(x['date_piece']), net(x['fournisseur']), net(x['reference']), net(x['libelle']), num(x['montant_ht']), num(x['montant_tva']), num(x['montant_ttc']), net(x['statut'])] for x in r],
                                                                [[None, 'Total', '', '', ht, tva, ttc, '']] if r else [], vide))]
    return Rapport('Dépenses et TVA', nom_projet, [('Projet', nom_projet), ('Période', f'du {quand(debut)} au {quand(fin)}')], blocs, nom_fichier('depenses', nom_projet, debut, fin))


def inventaire(stock, types, lieu, avec_photos):
    df = stock[stock.type_stock.isin(types)] if not stock.empty else stock
    r = [x for x in df.to_dict('records') if lieu is None or (net(x['emplacement']) or 'Non renseigné') == lieu]
    valeur, sans_prix = sum(num(x['valeur_stock']) for x in r), sum(num(x['prix_unitaire']) <= 0 for x in r)
    lieux = {}
    for x in r: lieux.setdefault(net(x['emplacement']) or 'Non renseigné', []).append(x)
    photos = sum(photos_stock.est_image(net(x['photo_chemin'])) for x in r)
    points = []
    if sans_prix: points.append(f"{pluriel(sans_prix, 'fiche')} sans prix : la valeur totale est sous-estimée.")
    if avec_photos and len(r) > photos: points.append(f"{pluriel(len(r) - photos, 'fiche')} sans photo.")
    vides = sum(num(x['stock_actuel']) <= 0 for x in r)
    if vides: points.append(f"{pluriel(vides, 'fiche')} avec un stock à zéro.")
    blocs = [('chiffres', [('Fiches', str(len(r)), False), ('Outils', str(sum(x['type_stock'] == 'OUTILLAGE' for x in r)), False), ('Matériaux', str(sum(x['type_stock'] == 'MATERIAU' for x in r)), False), ('Valeur connue', euros(valeur), False)])]
    if points: blocs += [('titre', 'À compléter'), ('points', points)]
    blocs += [('titre', 'Par emplacement'), ('table', Table('Par emplacement', [('Emplacement', 't', 90), ('Fiches', 'n', 25), ('Valeur connue', 'e', 40)],
              [[k, len(v), sum(num(x['valeur_stock']) for x in v)] for k, v in sorted(lieux.items())], [['Total', len(r), valeur]] if r else [], 'Aucun matériel.'))]
    if r: blocs.append(('titre', 'Liste du matériel'))
    cols = ([('Photo', 'i', 18)] if avec_photos else []) + [('Désignation', 't', 56 if avec_photos else 74), ('Référence et série', 't', 40), ('Quantité', 'n', 18), ('Unité', 't', 13), ('État', 't', 15), ('Valeur', 'e', 24)]
    for k, v in sorted(lieux.items()):
        lignes = []
        for x in sorted(v, key=lambda x: net(x['designation']).lower()):
            serie = net(x['numero_serie'])
            ligne = [net(x['designation']), net(x['reference']) + (f' (série {serie})' if serie else ''), num(x['stock_actuel']), net(x['unite']), net(x['etat_outillage']), num(x['valeur_stock']) if num(x['prix_unitaire']) > 0 else None]
            lignes.append(([net(x['photo_chemin'])] if avec_photos else []) + ligne)
        blocs.append(('table', Table(k, cols, lignes)))
    quoi = 'Outillage et matériaux' if len(types) > 1 else 'Outillage' if types == ['OUTILLAGE'] else 'Matériaux'
    return Rapport('Inventaire du matériel', quoi, [('Contenu', quoi), ('Emplacement', lieu or 'Tous')], blocs, nom_fichier('inventaire', quoi, lieu or '', date.today()))


# ---------- écran ----------
def afficher(rapport, store):
    genre = None
    for bloc in rapport.blocs:
        precedent, genre = genre, bloc[0]
        if genre == 'titre': st.subheader(bloc[1])
        elif genre == 'texte': st.caption(bloc[1])
        elif genre == 'points': st.markdown('\n'.join('- ' + re.sub(r'([\\`*_\[\]#$<>])', r'\\\1', x) for x in bloc[1]))
        elif genre == 'chiffres':
            for col, (nom, valeur, alerte) in zip(st.columns(len(bloc[1])), bloc[1]): col.metric(nom, valeur, '▼ à surveiller' if alerte else None, delta_color='red' if alerte else 'off', delta_arrow='off')
        elif genre == 'barres': st.bar_chart(pd.DataFrame(bloc[2], index=bloc[1]), stack=False, color=[GRIS, BLEU] if len(bloc[2]) > 1 else [BLEU], horizontal=True, sort=False)
        elif genre == 'image': st.caption(f'Fiche jointe au rapport : {bloc[1]}')
        elif genre == 'table':
            t = bloc[1]
            if not t.lignes: st.info(t.vide); continue
            if precedent == 'table' or t.colonnes[0][0] in ('Désignation', 'Photo'): st.markdown(f'**{t.nom}**')
            donnees, config = {}, {}
            for i, (titre, g, _) in enumerate(t.colonnes):
                valeurs = [l[i] for l in t.lignes + t.totaux]
                donnees[titre] = [photos_stock.vignette(store, v) or '' if g == 'i' else texte_cellule(v, g) for v in valeurs]
                config[titre] = st.column_config.ImageColumn(titre, width='small') if g == 'i' else st.column_config.TextColumn(titre, alignment='right' if g in 'exnp' else 'left')

            def style(ligne, t=t):
                total = f'background-color:{CLAIR};' if ligne.name >= len(t.lignes) else ''
                valeurs = (t.lignes + t.totaux)[ligne.name]
                return [total + (f'color:{ROUGE}' if en_alerte(v, g) else f'color:{ORANGE}' if g == 's' and v == 'Sans budget' else '') for v, (_, g, _) in zip(valeurs, t.colonnes)]
            df = pd.DataFrame(donnees)
            st.dataframe(df.style.apply(style, axis=1), hide_index=True, width='stretch', height='content' if len(df) <= 25 else 700, column_config=config)


# ---------- exports ----------
def photo(store, chemin):
    uri = photos_stock.vignette(store, chemin)
    return base64.b64decode(uri.split(',', 1)[1]) if uri else None


def graphique(categories, series):
    fig = Figure(figsize=(8, max(2.2, 0.34 * len(categories) * max(1, len(series) * 0.75) + 0.9)))
    ax = fig.subplots()
    haut, couleurs = 0.8 / len(series), [GRIS, BLEU] if len(series) > 1 else [BLEU]
    for i, (nom, valeurs) in enumerate(series.items()):
        ax.barh([y + (i - (len(series) - 1) / 2) * haut for y in range(len(categories))], valeurs, height=haut, label=nom, color=couleurs[i % 2])
    ax.set_yticks(range(len(categories)), [str(c).replace('$', r'\$') for c in categories], fontsize=8)
    ax.invert_yaxis()
    ax.xaxis.set_major_formatter(lambda v, _: f'{v:,.0f} €'.replace(',', ' '))
    ax.tick_params(axis='x', labelsize=8)
    ax.grid(axis='x', alpha=.25); ax.set_axisbelow(True)
    for cote in ('top', 'right', 'left'): ax.spines[cote].set_visible(False)
    if len(series) > 1: ax.legend(fontsize=8, frameon=False, loc='lower right')
    fig.tight_layout()
    sortie = io.BytesIO(); fig.savefig(sortie, format='png', dpi=160); sortie.seek(0)
    return sortie, fig.get_figheight() / fig.get_figwidth()


def en_pdf(rapport, store):
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import CondPageBreak, Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table as Grille
    if 'BeramSecours' not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont('BeramSecours', str(Path(matplotlib.get_data_path()) / 'fonts/ttf/DejaVuSans.ttf')))
    L = 182 * mm

    def sur(v, insecable=False):
        s = net(v)
        if insecable: s = s.replace(' ', '\u00a0')
        try: s.encode('cp1252'); police = False
        except UnicodeEncodeError: police = True
        s = s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('\n', '<br/>')
        return f'<font name="BeramSecours">{s}</font>' if police else s
    P = lambda nom, **k: ParagraphStyle(nom, fontName=k.pop('fontName', 'Helvetica'), **k)
    normal, titre = P('n', fontSize=9, leading=12.5), P('t', fontName='Helvetica-Bold', fontSize=13, leading=17, textColor=colors.HexColor(MARINE), spaceBefore=12, spaceAfter=5)
    note, groupe = P('o', fontSize=8, leading=11, textColor=colors.HexColor('#475569'), spaceBefore=3), P('g', fontName='Helvetica-Bold', fontSize=9.5, leading=13, spaceBefore=7, spaceAfter=3)
    cel = {(d, g): P(f'c{d}{g}', fontName='Helvetica-Bold' if g else 'Helvetica', fontSize=7.8, leading=9.8, alignment=TA_RIGHT if d else 0) for d in (0, 1) for g in (0, 1)}
    entete = {d: P(f'h{d}', fontName='Helvetica-Bold', fontSize=7.8, leading=9.8, textColor=colors.white, alignment=TA_RIGHT if d else 0) for d in (0, 1)}
    blanc, marine, clair, trait = colors.white, colors.HexColor(MARINE), colors.HexColor(CLAIR), colors.HexColor('#D5DCE8')

    bandeau = Grille([[Paragraph(sur(rapport.titre), P('b1', fontName='Helvetica-Bold', fontSize=19, leading=23, textColor=blanc))], [Paragraph(sur(rapport.sous_titre), P('b2', fontSize=11, leading=14, textColor=colors.HexColor('#C7D3E8')))]], colWidths=[L])
    bandeau.setStyle([('BACKGROUND', (0, 0), (-1, -1), marine), ('LEFTPADDING', (0, 0), (-1, -1), 12), ('TOPPADDING', (0, 0), (-1, 0), 11), ('BOTTOMPADDING', (0, -1), (-1, -1), 12)])
    infos = rapport.infos + [('Édité le', quand(date.today()))]
    paires = [infos[i:i + 2] for i in range(0, len(infos), 2)]
    fiche = Grille([[c for nom, v in paire for c in (Paragraph(sur(nom), cel[0, 1]), Paragraph(sur(v), cel[0, 0]))] + [''] * (4 - 2 * len(paire)) for paire in paires], colWidths=[24 * mm, 67 * mm] * 2)
    fiche.setStyle([('VALIGN', (0, 0), (-1, -1), 'TOP'), ('LINEBELOW', (0, 0), (-1, -1), .4, trait), ('LEFTPADDING', (0, 0), (-1, -1), 4)])
    suite = [bandeau, Spacer(1, 4 * mm), fiche, Spacer(1, 4 * mm)]

    def grille(t):
        droite = [g in 'exnp' for _, g, _ in t.colonnes]
        large = sum(w for *_, w in t.colonnes)
        largeurs = [w * mm * min(1, 182 / large) for *_, w in t.colonnes]
        lignes, style = [[Paragraph(sur(nom), entete[d]) for (nom, *_), d in zip(t.colonnes, droite)]], []
        for n, ligne in enumerate(t.lignes + t.totaux, 1):
            gras, cellules = int(n > len(t.lignes)), []
            for (nom, g, _), d, v in zip(t.colonnes, droite, ligne):
                if g == 'i':
                    data = photo(store, v)
                    cellules.append(Image(io.BytesIO(data), 14 * mm, 14 * mm, kind='proportional') if data else '')
                    continue
                s = sur(texte_cellule(v, g), g in 'exnpd')
                if en_alerte(v, g): s = f'<font color="{ROUGE}">{s}</font>'
                elif g == 's' and net(v) == 'Sans budget': s = f'<font color="{ORANGE}">{s}</font>'
                cellules.append(Paragraph(s, cel[int(d), gras]))
            lignes.append(cellules)
            if gras: style.append(('BACKGROUND', (0, n), (-1, n), clair))
        tableau = Grille(lignes, colWidths=largeurs, repeatRows=1, hAlign='LEFT')
        tableau.setStyle([('BACKGROUND', (0, 0), (-1, 0), marine), ('LINEBELOW', (0, 1), (-1, -1), .35, trait), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), ('LEFTPADDING', (0, 0), (-1, -1), 4), ('RIGHTPADDING', (0, 0), (-1, -1), 4), ('TOPPADDING', (0, 0), (-1, -1), 3), ('BOTTOMPADDING', (0, 0), (-1, -1), 3.5), ('NOSPLIT', (0, max(0, len(t.lignes) - 1)), (-1, -1)), *style])
        return tableau

    precedent = None
    for bloc in rapport.blocs:
        genre = bloc[0]
        if genre == 'titre': suite += [CondPageBreak(45 * mm), Paragraph(sur(bloc[1]), titre)]
        elif genre == 'texte': suite.append(Paragraph(sur(bloc[1]), note))
        elif genre == 'points': suite += [Paragraph(sur(x), P('li', fontSize=9, leading=12.5, leftIndent=10, bulletIndent=0, spaceAfter=2), bulletText='•') for x in bloc[1]]
        elif genre == 'chiffres':
            n = len(bloc[1])
            cartes = Grille([[Paragraph(sur(c[0]), P('k1', fontSize=7.8, leading=10, textColor=colors.HexColor('#475569'))) for c in bloc[1]],
                             [Paragraph(sur(c[1], True), P(f'k2{c[2]}', fontName='Helvetica-Bold', fontSize=12.5, leading=16, textColor=colors.HexColor(ROUGE if c[2] else MARINE))) for c in bloc[1]]], colWidths=[L / n] * n)
            cartes.setStyle([('BACKGROUND', (0, 0), (-1, -1), clair), ('LINEAFTER', (0, 0), (-2, -1), 3, blanc), ('LEFTPADDING', (0, 0), (-1, -1), 8), ('TOPPADDING', (0, 0), (-1, 0), 7), ('BOTTOMPADDING', (0, 1), (-1, 1), 8)])
            suite.append(cartes)
        elif genre == 'barres':
            png, ratio = graphique(bloc[1], bloc[2])
            hauteur = min(L * ratio, 210 * mm)
            suite += [Spacer(1, 3 * mm), Image(png, hauteur / ratio, hauteur)]
        elif genre == 'image':
            suite.append(Paragraph(sur(bloc[1]), groupe))
            try: suite.append(Image(io.BytesIO(photos_stock.reduire(store.get(bloc[2]))), 170 * mm, 215 * mm, kind='proportional'))
            except (OSError, ValueError, sqlite3.Error): suite.append(Paragraph('Fichier non intégrable.', note))
        elif genre == 'table':
            t = bloc[1]
            if precedent == 'table' or t.colonnes[0][0] in ('Désignation', 'Photo'): suite += [CondPageBreak(30 * mm), Paragraph(sur(t.nom), groupe)]
            suite.append(grille(t) if t.lignes else Paragraph(sur(t.vide), normal))
        precedent = genre

    def pied(c, d):
        c.saveState(); c.setFont('Helvetica', 7); c.setFillColor(colors.HexColor('#64748B'))
        c.drawString(14 * mm, 8 * mm, f'BERAM Construction, {rapport.titre}'); c.drawRightString(196 * mm, 8 * mm, f'Page {d.page}'); c.restoreState()
    sortie = io.BytesIO()
    SimpleDocTemplate(sortie, pagesize=A4, leftMargin=14 * mm - 6, rightMargin=14 * mm - 6, topMargin=14 * mm, bottomMargin=16 * mm, title=f'{rapport.titre}, {rapport.sous_titre}', author='BERAM Construction').build(suite, onFirstPage=pied, onLaterPages=pied)
    return sortie.getvalue()


def en_word(rapport, store):
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Mm, Pt, RGBColor
    propre = lambda v: re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', net(v))
    couleur = lambda h: RGBColor.from_string(h.lstrip('#'))
    doc = Document()
    s = doc.sections[0]
    s.page_width, s.page_height, s.left_margin, s.right_margin, s.top_margin, s.bottom_margin = Mm(210), Mm(297), Mm(14), Mm(14), Mm(15), Mm(15)
    doc.styles['Normal'].font.name, doc.styles['Normal'].font.size = 'Calibri', Pt(10)
    for n in ('Title', 'Heading 1', 'Heading 2'): doc.styles[n].font.color.rgb = couleur(MARINE)

    def fond(cellule, teinte):
        x = OxmlElement('w:shd')
        for k, v in (('val', 'clear'), ('color', 'auto'), ('fill', teinte.lstrip('#'))): x.set(qn('w:' + k), v)
        cellule._tc.get_or_add_tcPr().append(x)

    def ecrire(cellule, v, taille=8.5, gras=False, teinte=None, droite=False):
        p = cellule.paragraphs[0]
        p.paragraph_format.space_after = Pt(0)
        if droite: p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        r = p.add_run(propre(v)); r.font.size, r.bold = Pt(taille), gras
        if teinte: r.font.color.rgb = couleur(teinte)

    doc.add_heading(propre(rapport.titre), 0)
    doc.add_paragraph(' | '.join(f'{k} : {propre(v)}' for k, v in rapport.infos + [('Édité le', quand(date.today()))]))
    precedent = None
    for bloc in rapport.blocs:
        genre = bloc[0]
        if genre == 'titre': doc.add_heading(propre(bloc[1]), 1)
        elif genre == 'texte': doc.add_paragraph(propre(bloc[1])).runs[0].italic = True
        elif genre == 'points':
            for x in bloc[1]: doc.add_paragraph(propre(x), style='List Bullet')
        elif genre == 'chiffres':
            t = doc.add_table(2, len(bloc[1])); t.style = 'Table Grid'
            for i, (nom, v, alerte) in enumerate(bloc[1]):
                ecrire(t.cell(0, i), nom); ecrire(t.cell(1, i), v, 12, True, ROUGE if alerte else MARINE)
                fond(t.cell(0, i), CLAIR); fond(t.cell(1, i), CLAIR)
        elif genre == 'barres': doc.add_picture(graphique(bloc[1], bloc[2])[0], width=Mm(170))
        elif genre == 'image':
            doc.add_paragraph(propre(bloc[1]))
            try: doc.add_picture(io.BytesIO(photos_stock.reduire(store.get(bloc[2]))), width=Mm(150))
            except (OSError, ValueError, sqlite3.Error): doc.add_paragraph('Fichier non intégrable.')
        elif genre == 'table':
            b = bloc[1]
            if precedent == 'table' or b.colonnes[0][0] in ('Désignation', 'Photo'): doc.add_heading(propre(b.nom), 2)
            if not b.lignes: doc.add_paragraph(propre(b.vide)); precedent = genre; continue
            t = doc.add_table(1, len(b.colonnes)); t.style, t.autofit = 'Table Grid', False
            repete = OxmlElement('w:tblHeader'); repete.set(qn('w:val'), 'true'); t.rows[0]._tr.get_or_add_trPr().append(repete)
            ratio = min(1, 182 / sum(w for *_, w in b.colonnes))
            for i, (nom, g, _) in enumerate(b.colonnes):
                ecrire(t.rows[0].cells[i], nom, gras=True, teinte='#FFFFFF', droite=g in 'exnp'); fond(t.rows[0].cells[i], MARINE)
            for n, ligne in enumerate(b.lignes + b.totaux):
                gras, cellules = n >= len(b.lignes), t.add_row().cells
                for c, (nom, g, _), v in zip(cellules, b.colonnes, ligne):
                    if g == 'i':
                        data = photo(store, v)
                        if data: c.paragraphs[0].add_run().add_picture(io.BytesIO(data), width=Mm(13))
                    else: ecrire(c, texte_cellule(v, g), gras=gras, teinte=ROUGE if en_alerte(v, g) else None, droite=g in 'exnp')
                    if gras: fond(c, CLAIR)
            for i, (*_, w) in enumerate(b.colonnes):
                t.columns[i].width = Mm(w * ratio)
                for ligne in t.rows: ligne.cells[i].width = Mm(w * ratio)
        precedent = genre
    sortie = io.BytesIO(); doc.save(sortie)
    return sortie.getvalue()


def en_excel(rapport, store):
    from openpyxl import Workbook
    from openpyxl.drawing.image import Image
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    classeur = Workbook(); accueil = classeur.active; accueil.title = 'Synthèse'
    formats = {'e': '#,##0.00 "€"', 'x': '#,##0.00 "€";[Red]-#,##0.00 "€"', 'n': '#,##0.###', 'p': '0 "%"', 'd': 'dd/mm/yyyy'}
    plein = lambda h: PatternFill('solid', fgColor=h.lstrip('#'))

    def poser(f, l, c, v):
        cellule = f.cell(l, c)
        if isinstance(v, str):
            cellule.value = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', v)
            if cellule.data_type == 'f': cellule.data_type = 's'  # un libellé commençant par = reste du texte
        else: cellule.value = v
        return cellule
    poser(accueil, 1, 1, f'{rapport.titre}, {rapport.sous_titre}').font = Font(bold=True, size=15, color=MARINE.lstrip('#'))
    l = 3
    for k, v in rapport.infos + [('Édité le', quand(date.today()))]:
        poser(accueil, l, 1, k).font = Font(bold=True); poser(accueil, l, 2, v); l += 1
    l += 1
    for bloc in rapport.blocs:
        if bloc[0] == 'chiffres':
            for nom, v, alerte in bloc[1]:
                poser(accueil, l, 1, nom); c = poser(accueil, l, 2, v); c.font = Font(bold=True, color=(ROUGE if alerte else MARINE).lstrip('#')); l += 1
            l += 1
        elif bloc[0] in ('points', 'texte'):
            for x in bloc[1] if bloc[0] == 'points' else [bloc[1]]:
                c = poser(accueil, l, 1, x); accueil.merge_cells(start_row=l, start_column=1, end_row=l, end_column=2)
                c.alignment = Alignment(wrap_text=True, vertical='top'); accueil.row_dimensions[l].height = 15 * (len(x) // 95 + 1); l += 1
            l += 1
    accueil.column_dimensions['A'].width, accueil.column_dimensions['B'].width = 34, 62
    noms = {'synthèse'}
    for bloc in rapport.blocs:
        if bloc[0] != 'table' or not bloc[1].lignes: continue
        t = bloc[1]
        court = re.sub(r'[\[\]:*?/\\]', ' ', t.nom).strip(" '")[:31] or 'Tableau'
        nom, n = court, 2
        while nom.lower() in noms: nom = f'{court[:27]} ({n})'; n += 1
        noms.add(nom.lower())
        f = classeur.create_sheet(nom)
        for i, (titre, g, w) in enumerate(t.colonnes, 1):
            c = poser(f, 1, i, titre); c.font, c.fill = Font(bold=True, color='FFFFFF'), plein(MARINE)
            c.alignment = Alignment(horizontal='right' if g in 'exnp' else 'left')
            f.column_dimensions[get_column_letter(i)].width = max(12, w * .62)
        for r, ligne in enumerate(t.lignes + t.totaux, 2):
            gras = r > len(t.lignes) + 1
            for i, ((_, g, _), v) in enumerate(zip(t.colonnes, ligne), 1):
                if g == 'i':
                    data = photo(store, v)
                    if data:
                        image = Image(io.BytesIO(data)); echelle = 54 / max(image.width, image.height)
                        image.width, image.height = image.width * echelle, image.height * echelle
                        f.add_image(image, f'{get_column_letter(i)}{r}'); f.row_dimensions[r].height = 44
                    continue
                c = poser(f, r, i, v if g in 'exnpd' else net(v))
                if g in formats: c.number_format = formats[g]
                c.alignment = Alignment(vertical='center', wrap_text=g == 't')
                if gras: c.font, c.fill = Font(bold=True), plein(CLAIR)
                elif en_alerte(v, g): c.font = Font(color=ROUGE.lstrip('#'))
        f.freeze_panes = 'A2'; f.auto_filter.ref = f'A1:{get_column_letter(len(t.colonnes))}{len(t.lignes) + 1}'
    for f in classeur:
        f.page_setup.orientation, f.page_setup.paperSize, f.page_setup.fitToWidth, f.page_setup.fitToHeight = 'landscape', 9, 1, 0
        f.sheet_properties.pageSetUpPr.fitToPage = True
    sortie = io.BytesIO(); classeur.save(sortie)
    return sortie.getvalue()


# ---------- page ----------
def page(qdf, resume, stock, store, fusionner, envoyer, pid):
    st.header('Rapports')
    choix = st.segmented_control('Rapport', list(EXPLICATIONS), default=SUIVI, key='rapport_choix', required=True, label_visibility='collapsed')
    st.caption(EXPLICATIONS[choix])
    annexes = []
    if choix != INVENTAIRE and pid is None:
        st.warning('Aucun projet disponible.')
        return
    if choix == SUIVI: rapport = suivi(qdf, resume, pid)
    elif choix == CHIFFRAGE:
        c1, c2 = st.columns([1, 2])
        taux = c1.selectbox('TVA estimée', [None, 20.0, 10.0, 5.5], format_func=lambda x: 'Sans TVA (HT seul)' if x is None else f"{texte_cellule(x, 'n')} %", key='rapport_tva', help='Le chiffrage ne contient pas de taux de TVA. Ce taux s’applique à l’ensemble du rapport.')
        with c2:
            detail = st.checkbox('Détail ligne par ligne', value=True, key='rapport_detail')
            devis = st.checkbox('Devis externes et leurs pièces PDF', value=True, key='rapport_devis')
            fiche = st.checkbox('Fiches techniques des articles utilisés', key='rapport_fiches')
        rapport = chiffrage(qdf, resume, pid, taux, detail, devis, fiche)
        lignes = resume(pid)[2]
        sans_prix = 0 if lignes.empty else int((lignes.prix_unitaire.fillna(0) <= 0).sum())
        if sans_prix: st.warning(f"{pluriel(sans_prix, 'ligne')} sans prix : le total est sous-estimé.")
        if fiche: annexes += [c for _, c in fiches(qdf, lignes) if c.lower().endswith('.pdf')]
        if devis: annexes += [net(c) for c in qdf("SELECT dp.chemin FROM devis_pieces dp JOIN devis_externes d ON d.id=dp.devis_id WHERE d.projet_id=? AND LOWER(dp.chemin) LIKE '%.pdf' ORDER BY dp.id", (pid,)).chemin]
    elif choix == DEPENSES:
        auj = date.today()
        c1, c2, c3 = st.columns(3)
        tous = c1.selectbox('Projets', [False, True], format_func=lambda x: 'Tous les projets' if x else 'Projet actif', key='rapport_tous')
        debut = c2.date_input('Du', value=date(auj.year, 1, 1), format='DD/MM/YYYY', key='rapport_debut')
        fin = c3.date_input('Au', value=date(auj.year, 12, 31), format='DD/MM/YYYY', key='rapport_fin')
        if not debut or not fin or debut > fin: st.error('Vérifiez la période : la date de début doit précéder la date de fin.'); return
        rapport = depenses(qdf, None if tous else pid, 'Tous les projets' if tous else net(resume(pid)[0]['nom']), debut, fin)
    else:
        df = stock()
        c1, c2, c3 = st.columns(3, vertical_alignment='bottom')
        quoi = c1.selectbox('Matériel', ['Outillage et matériaux', 'Outillage', 'Matériaux'], key='rapport_materiel')
        lieux = sorted({net(x) or 'Non renseigné' for x in df.emplacement}) if not df.empty else []
        lieu = c2.selectbox('Emplacement', [None] + lieux, format_func=lambda x: x or 'Tous', key='rapport_lieu')
        photos = c3.checkbox('Avec les photos', value=True, key='rapport_photos')
        rapport = inventaire(df, {'Outillage': ['OUTILLAGE'], 'Matériaux': ['MATERIAU']}.get(quoi, ['OUTILLAGE', 'MATERIAU']), lieu, photos)

    pdf = lambda: fusionner(en_pdf(rapport, store), annexes) if annexes else en_pdf(rapport, store)
    c1, c2, c3 = st.columns(3)
    c1.download_button('Télécharger en PDF', pdf, f'{rapport.fichier}.pdf', 'application/pdf', type='primary', width='stretch', on_click='ignore', icon=':material/picture_as_pdf:', key='rapport_pdf')
    c2.download_button('Télécharger en Word', lambda: en_word(rapport, store), f'{rapport.fichier}.docx', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', width='stretch', on_click='ignore', icon=':material/description:', key='rapport_word')
    c3.download_button('Télécharger en Excel', lambda: en_excel(rapport, store), f'{rapport.fichier}.xlsx', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', width='stretch', on_click='ignore', icon=':material/table_view:', key='rapport_excel')
    if annexes: st.caption('Les pièces PDF sont ajoutées à la fin du rapport PDF uniquement.')
    with st.expander('Envoyer le rapport par e-mail', icon=':material/mail:'):
        st.caption('L’envoi utilise les paramètres e-mail définis dans Réglages.')
        with st.form(f'rapport_email_{choix}'):
            a = st.text_input('Destinataire *')
            objet = st.text_input('Objet', value=f'{rapport.titre}, {rapport.sous_titre}')
            corps = st.text_area('Message', value=f'Bonjour,\n\nVeuillez trouver ci-joint le rapport « {rapport.titre} », {rapport.sous_titre}.\n\nCordialement')
            if st.form_submit_button('Envoyer le PDF par e-mail', type='primary'):
                if '@' not in a: st.error('Veuillez saisir une adresse e-mail valide.')
                else:
                    try: envoyer(a.strip(), objet.strip(), corps, pdf(), f'{rapport.fichier}.pdf')
                    except Exception as exc: st.error(f'Échec de l’envoi : {exc}')
                    else: st.success('Rapport envoyé par e-mail.')
    st.divider()
    afficher(rapport, store)
