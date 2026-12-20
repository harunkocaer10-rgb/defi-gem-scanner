import json
import os
import streamlit as st
import requests
import pandas as pd

st.set_page_config(page_title="On-Chain Alpha & Hidden Gem Scanner", layout="wide")
st.title("🔎 On-Chain Alpha & Hidden Gem Scanner (Pro v4.2)")
st.caption("Kombiniert 24h/7d TVL-Momentum, Active Loans (Kredite), Gebühren & Umsatz (Fees/Revenue) und Watchlist.")

WATCHLIST_FILE = "watchlist.json"

def load_watchlist():
    if os.path.exists(WATCHLIST_FILE):
        try:
            with open(WATCHLIST_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return ["Wildcat Protocol"]
    # Standardmäßig Wildcat Protocol vormerken, damit deine Merkliste direkt gefüllt ist
    default_list = ["Wildcat Protocol"]
    save_watchlist(default_list)
    return default_list

def save_watchlist(items):
    with open(WATCHLIST_FILE, "w", encoding="utf-8") as f:
        json.dump(sorted(list(set(items))), f, ensure_ascii=False, indent=2)

@st.cache_data(ttl=600)
def load_all_data():
    base = "https://" + "api.llama.fi"
    p_resp = requests.get(f"{base}/protocols", timeout=30)
    p_resp.raise_for_status()
    protocols = p_resp.json()

    fees_map = {}
    try:
        f_resp = requests.get(
            f"{base}/overview/fees?excludeTotalDataChart=true&excludeTotalDataChartBreakdown=true",
            timeout=30,
        )
        if f_resp.status_code == 200:
            for item in f_resp.json().get("protocols", []):
                name_key = (item.get("name") or "").lower()
                fees_map[name_key] = item.get("total7d") or 0
    except Exception:
        pass

    rev_map = {}
    try:
        r_resp = requests.get(
            f"{base}/overview/fees?excludeTotalDataChart=true&excludeTotalDataChartBreakdown=true&dataType=dailyRevenue",
            timeout=30,
        )
        if r_resp.status_code == 200:
            for item in r_resp.json().get("protocols", []):
                name_key = (item.get("name") or "").lower()
                rev_map[name_key] = item.get("total7d") or 0
    except Exception:
        pass

    return protocols, fees_map, rev_map

with st.spinner("Lade Live-Daten von DeFiLlama..."):
    protocols, fees_map, rev_map = load_all_data()

watchlist = load_watchlist()

# --- Seitenleiste: Filter & Merkliste ---
st.sidebar.header("🎯 Such-Filter")
only_watchlist = st.sidebar.checkbox("⭐ Nur meine Merkliste anzeigen", value=False)
exclude_subprotocols = st.sidebar.checkbox("Unter-Produkte (z. B. V2/V3/Pro) ausblenden", value=True)
only_no_token = st.sidebar.checkbox("Nur Projekte OHNE eigenen Token", value=False)
only_with_fees = st.sidebar.checkbox("Nur Protokolle mit echten Fees (> 0 $)", value=False)
only_with_rev = st.sidebar.checkbox("Nur Protokolle mit echtem Revenue (> 0 $)", value=False)
exclude_cex = st.sidebar.checkbox("Zentrale Börsen (CEX) ausblenden", value=True)

min_tvl = st.sidebar.number_input("Mindest-TVL ($)", value=1_000_000, step=500_000)
max_tvl = st.sidebar.number_input("Maximal-TVL ($)", value=300_000_000, step=10_000_000)
min_7d = st.sidebar.slider("Min. 7-Tage TVL-Wachstum (%)", min_value=-50, max_value=200, value=10)
min_24h = st.sidebar.slider("Min. 24h TVL-Wachstum (%)", min_value=-50, max_value=100, value=-10)

all_chains = sorted({c for p in protocols for c in p.get("chains", [])})
selected_chains = st.sidebar.multiselect("Chains filtern (leer = alle)", all_chains)

all_cats = sorted({p.get("category") for p in protocols if p.get("category")})
selected_cats = st.sidebar.multiselect("Kategorien (z. B. Dexs, Derivatives, Lending)", all_cats)

# --- Daten verarbeiten & Gem-Score berechnen ---
rows = []
for p in protocols:
    name = p.get("name") or ""
    symbol = p.get("symbol") or ""
    parent_raw = p.get("parentProtocol") or ""
    parent_clean = parent_raw.replace("parent#", "").replace("-", " ").title() if parent_raw else "Eigenständig"
    has_token = bool(p.get("mcap") or (symbol and symbol != "-"))

    tvl = p.get("tvl") or 0
    # Active Loans (Borrowed) aus chainTvls summieren
    chain_tvls = p.get("chainTvls") or {}
    borrowed = sum(
        val for key, val in chain_tvls.items()
        if isinstance(val, (int, float)) and key.endswith("-borrowed")
    )

    c7 = p.get("change_7d")
    c1 = p.get("change_1d")
    mcap = p.get("mcap")
    cat = p.get("category") or ""
    chains = p.get("chains") or []

    if only_watchlist:
        if name not in watchlist:
            continue
    else:
        if exclude_cex and cat == "CEX":
            continue
        if exclude_subprotocols and parent_raw:
            continue
        if not (min_tvl <= tvl <= max_tvl):
            continue
        if c7 is None or c7 < min_7d:
            continue
        if c1 is not None and c1 < min_24h:
            continue
        if only_no_token and has_token:
            continue
        if selected_chains and not any(c in selected_chains for c in chains):
            continue
        if selected_cats and cat not in selected_cats:
            continue

    fees_7d = fees_map.get(name.lower()) or 0
    rev_7d = rev_map.get(name.lower()) or 0

    if not only_watchlist:
        if only_with_fees and fees_7d <= 0:
            continue
        if only_with_rev and rev_7d <= 0:
            continue

    effective_capital = tvl + borrowed
    ratio = round(mcap / effective_capital, 2) if (mcap and effective_capital > 0) else None
    annualized_yield = ((fees_7d * 52) / effective_capital * 100) if (effective_capital > 0 and fees_7d > 0) else 0.0

    # Hidden-Gem-Score (0 bis 100 Punkte)
    score = 0
    if c7 is not None:
        score += min(max(c7, 0) * 0.4, 30)
    if c1 is not None:
        score += min(max(c1, 0) * 0.5, 10)
    if annualized_yield > 0:
        score += min(annualized_yield * 0.8, 25)
    if rev_7d > 0:
        score += 10
    if not has_token:
        score += 25
    elif ratio is not None and ratio < 0.5:
        score += 20
    elif ratio is not None and ratio < 1.0:
        score += 12

    slug = p.get("slug", "")
    llama_url = "https://defillama" + f".com/protocol/{slug}" if slug else ""
    gh_search = "https://github" + f".com/search?q={requests.utils.quote(name)}&type=repositories"

    rows.append({
        "Merkliste": "⭐" if name in watchlist else "",
        "Gem-Score": round(score, 1),
        "Name": name,
        "Token": symbol if (symbol and symbol != "-") else "Kein Token",
        "Status": parent_clean,
        "Kategorie": cat,
        "Chains": ", ".join(chains[:3]),
        "TVL ($)": round(tvl),
        "Active Loans ($)": round(borrowed),
        "24h TVL (%)": round(c1, 1) if c1 is not None else 0.0,
        "7d TVL (%)": round(c7, 1) if c7 is not None else 0.0,
        "Fees 7d ($)": round(fees_7d),
        "Fees/Kapital (%)": round(annualized_yield, 1),
        "Revenue 7d ($)": round(rev_7d),
        "MCap ($)": round(mcap) if mcap else None,
        "MCap/Kapital": ratio,
        "DeFiLlama": llama_url,
        "GitHub": gh_search,
    })

df = pd.DataFrame(rows)

col1, col2, col3, col4 = st.columns(4)
col1.metric("Gefundene Projekte", len(df))
col2.metric("Auf deiner Merkliste", len(watchlist))
col3.metric("Mit echtem Revenue (7d > 0)", int((df["Revenue 7d ($)"] > 0).sum()) if not df.empty else 0)
col4.metric("Top Gem-Score", f"{df['Gem-Score'].max():.1f} / 100" if not df.empty else "-")

with st.expander("⭐ Persönliche Merkliste verwalten (wird dauerhaft auf deinem PC gespeichert)"):
    all_names = sorted({p.get("name") for p in protocols if p.get("name")})
    updated_watchlist = st.multiselect(
        "Projekte auswählen oder entfernen:",
        options=all_names,
        default=[w for w in watchlist if w in all_names],
    )
    if updated_watchlist != watchlist:
        save_watchlist(updated_watchlist)
        st.rerun()

if not df.empty:
    df = df.sort_values(by="Gem-Score", ascending=False)

    st.dataframe(
        df,
        use_container_width=True,
        hide_index=True,
        column_config={
            "Gem-Score": st.column_config.ProgressColumn(
                "Gem-Score", min_value=0, max_value=100, format="%.1f"
            ),
            "TVL ($)": st.column_config.NumberColumn(format="$%d"),
            "Active Loans ($)": st.column_config.NumberColumn(format="$%d"),
            "Fees 7d ($)": st.column_config.NumberColumn(format="$%d"),
            "Revenue 7d ($)": st.column_config.NumberColumn(format="$%d"),
            "MCap ($)": st.column_config.NumberColumn(format="$%d"),
            "DeFiLlama": st.column_config.LinkColumn("Chart", display_text="DeFiLlama"),
            "GitHub": st.column_config.LinkColumn("Code", display_text="GitHub"),
        },
    )

    csv = df.to_csv(index=False).encode("utf-8")
    st.download_button(
        label="📥 Liste als CSV-Tabelle herunterladen",
        data=csv,
        file_name="hidden_gems_v4_2_scan.csv",
        mime="text/csv",
    )
else:
    st.info("Keine Treffer mit diesen Einstellungen – lockere links die Filter etwas.")
