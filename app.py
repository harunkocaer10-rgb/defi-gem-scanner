import json
import os
import streamlit as st
import requests
import pandas as pd

st.set_page_config(page_title="Early-Token On-Chain Gem Scanner", layout="wide")
st.title("💎 Early-Token On-Chain Gem Scanner (v5.0)")
st.caption("Findet unterbewertete Projekte MIT eigenem Token: Niedrige MCap im Vergleich zu TVL & echten Gebühren.")

WATCHLIST_FILE = "watchlist.json"

def load_watchlist():
    if os.path.exists(WATCHLIST_FILE):
        try:
            with open(WATCHLIST_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []
    return []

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

with st.spinner("Scanne alle Token-Projekte auf DeFiLlama..."):
    protocols, fees_map, rev_map = load_all_data()

watchlist = load_watchlist()

# --- Seitenleiste: Filter für frühe Token-Projekte ---
st.sidebar.header("🎯 Early-Token Filter")
only_watchlist = st.sidebar.checkbox("⭐ Nur meine Merkliste anzeigen", value=False)
require_token = st.sidebar.checkbox("🪙 Nur Projekte MIT eigenem Token (MCap > 0)", value=True)
exclude_subprotocols = st.sidebar.checkbox("Unter-Produkte (V2/V3/Pro) ausblenden", value=True)
exclude_cex = st.sidebar.checkbox("Zentrale Börsen (CEX) ausblenden", value=True)

st.sidebar.subheader("💰 Bewertungs-Grenzen (Early Stage)")
min_mcap = st.sidebar.number_input("Mindest-MCap ($)", value=1_000_000, step=1_000_000)
max_mcap = st.sidebar.number_input("Maximal-MCap ($)", value=150_000_000, step=10_000_000)
max_mcap_tvl = st.sidebar.slider("Max. MCap / Kapital-Verhältnis (niedriger = günstiger)", 0.1, 10.0, 2.5, 0.1)

st.sidebar.subheader("📈 Wachstum & Einnahmen")
min_tvl = st.sidebar.number_input("Mindest-TVL ($)", value=1_000_000, step=500_000)
min_7d = st.sidebar.slider("Min. 7-Tage TVL-Wachstum (%)", min_value=-50, max_value=200, value=5)
only_with_fees = st.sidebar.checkbox("Nur Projekte mit echten Fees (> 0 $)", value=True)

all_chains = sorted({c for p in protocols for c in p.get("chains", [])})
selected_chains = st.sidebar.multiselect("Chains filtern (leer = alle)", all_chains)

all_cats = sorted({p.get("category") for p in protocols if p.get("category")})
selected_cats = st.sidebar.multiselect("Kategorien (z. B. Dexs, Derivatives, Lending)", all_cats)

# --- Daten verarbeiten & Token-Gem-Score berechnen ---
rows = []
for p in protocols:
    name = p.get("name") or ""
    symbol = p.get("symbol") or ""
    parent_raw = p.get("parentProtocol") or ""
    parent_clean = parent_raw.replace("parent#", "").replace("-", " ").title() if parent_raw else "Eigenständig"

    tvl = p.get("tvl") or 0
    mcap = p.get("mcap") or 0
    chain_tvls = p.get("chainTvls") or {}
    borrowed = sum(
        val for key, val in chain_tvls.items()
        if isinstance(val, (int, float)) and key.endswith("-borrowed")
    )
    effective_capital = tvl + borrowed

    c7 = p.get("change_7d")
    c1 = p.get("change_1d")
    cat = p.get("category") or ""
    chains = p.get("chains") or []

    fees_7d = fees_map.get(name.lower()) or 0
    rev_7d = rev_map.get(name.lower()) or 0
    ratio = round(mcap / effective_capital, 2) if (mcap > 0 and effective_capital > 0) else None

    if only_watchlist:
        if name not in watchlist:
            continue
    else:
        if exclude_cex and cat == "CEX":
            continue
        if exclude_subprotocols and parent_raw:
            continue
        if require_token and mcap <= 0:
            continue
        if mcap > 0 and not (min_mcap <= mcap <= max_mcap):
            continue
        if effective_capital < min_tvl:
            continue
        if ratio is not None and ratio > max_mcap_tvl:
            continue
        if c7 is None or c7 < min_7d:
            continue
        if only_with_fees and fees_7d <= 0:
            continue
        if selected_chains and not any(c in selected_chains for c in chains):
            continue
        if selected_cats and cat not in selected_cats:
            continue

    # Jährliche Gebühren im Verhältnis zur Marktkapitalisierung (wie günstig ist der Token im Vergleich zum Umsatz?)
    fees_to_mcap = ((fees_7d * 52) / mcap * 100) if (mcap > 0 and fees_7d > 0) else 0.0

    # Early-Token Gem-Score (0 bis 100 Punkte)
    score = 0
    # 1. Unterbewertung MCap/Kapital (max 35 Punkte)
    if ratio is not None:
        if ratio <= 0.3:
            score += 35
        elif ratio <= 0.6:
            score += 28
        elif ratio <= 1.0:
            score += 20
        elif ratio <= 2.0:
            score += 10
    # 2. Echter Cashflow im Verhältnis zur MCap (max 35 Punkte)
    if fees_to_mcap > 0:
        score += min(fees_to_mcap * 0.7, 25)
    if rev_7d > 0:
        score += 10
    # 3. Aktuelles TVL-Wachstum 7d + 24h (max 30 Punkte)
    if c7 is not None:
        score += min(max(c7, 0) * 0.4, 22)
    if c1 is not None:
        score += min(max(c1, 0) * 0.5, 8)

    slug = p.get("slug", "")
    llama_url = "https://defillama" + f".com/protocol/{slug}" if slug else ""
    cg_search = "https://www.coingecko" + f".com/en/search?query={requests.utils.quote(symbol if symbol and symbol != '-' else name)}"

    rows.append({
        "Merkliste": "⭐" if name in watchlist else "",
        "Gem-Score": round(score, 1),
        "Name": name,
        "Token": symbol if (symbol and symbol != "-") else "Kein Token",
        "MCap ($)": round(mcap) if mcap > 0 else None,
        "TVL + Loans ($)": round(effective_capital),
        "MCap/Kapital": ratio,
        "7d TVL (%)": round(c7, 1) if c7 is not None else 0.0,
        "24h TVL (%)": round(c1, 1) if c1 is not None else 0.0,
        "Fees 7d ($)": round(fees_7d),
        "Fees/MCap (Jahr %)": round(fees_to_mcap, 1),
        "Revenue 7d ($)": round(rev_7d),
        "Kategorie": cat,
        "Chains": ", ".join(chains[:3]),
        "DeFiLlama": llama_url,
        "CoinGecko": cg_search,
    })

df = pd.DataFrame(rows)

col1, col2, col3, col4 = st.columns(4)
col1.metric("Gefundene Token-Gems", len(df))
col2.metric("Unterbewertet (MCap < TVL)", int((df["MCap/Kapital"] < 1.0).sum()) if not df.empty else 0)
col3.metric("Mit echtem Revenue (7d > 0)", int((df["Revenue 7d ($)"] > 0).sum()) if not df.empty else 0)
col4.metric("Top Gem-Score", f"{df['Gem-Score'].max():.1f} / 100" if not df.empty else "-")

with st.expander("⭐ Persönliche Merkliste verwalten"):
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
            "MCap ($)": st.column_config.NumberColumn(format="$%d"),
            "TVL + Loans ($)": st.column_config.NumberColumn(format="$%d"),
            "Fees 7d ($)": st.column_config.NumberColumn(format="$%d"),
            "Revenue 7d ($)": st.column_config.NumberColumn(format="$%d"),
            "DeFiLlama": st.column_config.LinkColumn("Chart", display_text="DeFiLlama"),
            "CoinGecko": st.column_config.LinkColumn("Kurs/Börsen", display_text="CoinGecko"),
        },
    )

    csv = df.to_csv(index=False).encode("utf-8")
    st.download_button(
        label="📥 Token-Gems als CSV herunterladen",
        data=csv,
        file_name="early_token_gems_v5.csv",
        mime="text/csv",
    )
else:
    st.info("Keine Treffer – erhöhe links z. B. 'Max. MCap / Kapital-Verhältnis' oder senke 'Min. 7-Tage TVL-Wachstum'.")
