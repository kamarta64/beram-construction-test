"""BERAM V16: cloud persistence pilot (fictional data only)."""
from decimal import Decimal

import psycopg
from psycopg.rows import dict_row
import streamlit as st

st.set_page_config(page_title="BERAM – Test Supabase", page_icon="🏗️", layout="wide")
st.title("BERAM · Test de persistance Supabase")
st.caption("Environnement BERAM-TEST — uniquement des articles fictifs, indépendant de BERAM64.")


def connexion():
    p = st.secrets["postgres"]
    return psycopg.connect(
        host=p["host"], port=int(p.get("port", 5432)), dbname="postgres",
        user=p["user"], password=p["password"], sslmode="require",
        connect_timeout=10, row_factory=dict_row,
    )


def lire():
    with connexion() as conn:
        identite = conn.execute("SELECT current_user AS role, current_database() AS database").fetchone()
        rows = conn.execute("SELECT id, reference, designation, prix_unitaire, created_at FROM beram_test.articles_test ORDER BY id").fetchall()
        return identite, rows


def ecrire(sql, params):
    # The connection context commits on success and rolls back on error.
    with connexion() as conn:
        return conn.execute(sql, params).rowcount


def prix(valeur):
    return Decimal(str(valeur)).quantize(Decimal("0.01"))


def enregistrer(sql, params, succes):
    try:
        count = ecrire(sql, params)
    except psycopg.errors.UniqueViolation:
        st.error("Cette référence existe déjà.")
    except psycopg.Error:
        st.error("Écriture impossible. Vérifie les droits du rôle de test et la connexion.")
    else:
        st.session_state["resultat"] = succes if count == 1 else "Aucune ligne modifiée. Actualise la page."
        st.rerun()


try:
    identite, lignes = lire()
except (FileNotFoundError, KeyError, st.errors.StreamlitSecretNotFoundError):
    st.info("La connexion n'est pas configurée. Renseigne la section [postgres] dans les Secrets Streamlit selon le guide du dépôt.")
    st.stop()
except psycopg.Error:
    st.error("Connexion impossible. Vérifie l'hôte du Session pooler, le nom du rôle et son mot de passe dans les Secrets Streamlit.")
    st.stop()

# Protect against accidental use of the administrator account.
if identite["role"] != "beram_test_app":
    st.error("Le pilote exige le rôle dédié beram_test_app ; ne pas utiliser les identifiants postgres administrateur.")
    st.stop()

st.success("Connecté à PostgreSQL avec le rôle dédié beram_test_app.")
if "resultat" in st.session_state:
    st.success(st.session_state.pop("resultat"))

col1, col2 = st.columns(2)
col1.metric("Articles fictifs", len(lignes))
col2.metric("Stockage", "PostgreSQL")
st.dataframe(lignes, hide_index=True, use_container_width=True,
    column_config={"id": "ID", "reference": "Référence", "designation": "Désignation",
                   "prix_unitaire": st.column_config.NumberColumn("Prix unitaire", format="%.2f €"),
                   "created_at": "Création"})
if st.button("Relire la base", icon="🔄"):
    st.rerun()

st.subheader("Ajouter un article fictif")
with st.form("nouveau"):
    ref = st.text_input("Référence", max_chars=50)
    designation = st.text_input("Désignation", max_chars=200)
    montant = st.number_input("Prix unitaire (€)", min_value=0.0, max_value=999999.0, step=0.01, format="%.2f")
    if st.form_submit_button("Enregistrer dans Supabase"):
        if not ref.strip() or not designation.strip():
            st.warning("Renseigne la référence et la désignation.")
        else:
            enregistrer("INSERT INTO beram_test.articles_test(reference,designation,prix_unitaire) VALUES (%s,%s,%s)",
                        (ref.strip(), designation.strip(), prix(montant)), "Article enregistré dans Supabase.")

if lignes:
    st.subheader("Modifier ou supprimer un article")
    par_id = {r["id"]: r for r in lignes}
    selection = st.selectbox("Article", list(par_id), format_func=lambda k: f"{par_id[k]['reference']} — {par_id[k]['designation']}")
    article = par_id[selection]
    with st.form(f"modifier_{selection}"):
        nouveau_nom = st.text_input("Désignation", value=article["designation"], max_chars=200)
        nouveau_prix = st.number_input("Prix unitaire (€)", value=float(article["prix_unitaire"]), min_value=0.0, max_value=999999.0, step=0.01, format="%.2f")
        if st.form_submit_button("Modifier"):
            if not nouveau_nom.strip():
                st.warning("Renseigne une désignation.")
            else:
                enregistrer("UPDATE beram_test.articles_test SET designation=%s, prix_unitaire=%s WHERE id=%s",
                            (nouveau_nom.strip(), prix(nouveau_prix), selection), "Article modifié dans Supabase.")
    with st.form(f"supprimer_{selection}"):
        confirmation = st.checkbox("Confirmer la suppression de cet article fictif")
        if st.form_submit_button("Supprimer"):
            if confirmation:
                enregistrer("DELETE FROM beram_test.articles_test WHERE id=%s", (selection,), "Article supprimé dans Supabase.")
            else:
                st.warning("Coche la confirmation avant de supprimer.")

st.divider()
st.info("Pour vérifier la persistance : ajoute un article, note sa référence, redémarre l'application Streamlit puis recherche l'article dans ce tableau. Aucune donnée n'est stockée sur le disque Streamlit.")
