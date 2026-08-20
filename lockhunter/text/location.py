"""Where a listing is, said the same way whoever wrote it.

Most single-country marketplaces never print a location on their search
cards, so the column sat empty for the bulk of results. A site whose country
is unambiguous supplies the default - as a FALLBACK only, never overwriting a
location the site really gave, which matters on eBay where cross-border items
say 'from X' and a card with no location is a domestic one.

The rest is display normalisation: dozens of spellings of the United States
and the United Kingdom, and ISO-2 codes turned back into names.
"""
import re


# ------------------------------------------------- default listing location
# Most single-country marketplaces never print a location on their search
# cards, so the Location column sat empty for the bulk of results. For sites
# whose country is unambiguous, an empty location now falls back to the
# marketplace's home country. Fallback ONLY: a location the site actually
# provided is never overwritten (matters on eBay, where cross-border items
# state "from X" — an eBay card with NO location is a domestic listing, which
# is exactly what these defaults say). Keys are the EXACT `site` labels the
# probes emit; country names follow _COUNTRY_META's canonical spellings.
# Deliberately unmapped (sellers everywhere, no honest default): Catawiki,
# Delcampe, Etsy, Vinted, LiveAuctioneers. Facebook Marketplace and the LPU
# Lock Bazaar already carry real locations and never reach the fallback.
_SITE_DEFAULT_LOCATION = {
    # eBay: regional domain = that country; bare "eBay" is www.ebay.com,
    # where a card without a "from X" line is a United States listing.
    "eBay": "United States",
    "eBay (co.uk)": "United Kingdom", "eBay (de)": "Germany",
    "eBay (at)": "Austria", "eBay (ch)": "Switzerland",
    "eBay (it)": "Italy", "eBay (fr)": "France", "eBay (es)": "Spain",
    "eBay (nl)": "Netherlands", "eBay (com.au)": "Australia",
    # single-country marketplaces (labels verified against by_name /
    # _generic_probe call sites)
    "Leboncoin": "France", "Kleinanzeigen": "Germany",
    "Ricardo": "Switzerland", "Marktplaats": "Netherlands",
    "Tradera": "Sweden", "Blocket": "Sweden", "Subito": "Italy",
    "Willhaben": "Austria", "2dehands": "Belgium",
    "Buyee (JP)": "Japan", "Yahoo Auctions JP": "Japan", "Mercari JP": "Japan",
    "Tori.fi (FI)": "Finland", "Huuto.net (FI)": "Finland",
    "Gumtree (UK)": "United Kingdom", "Gumtree (AU)": "Australia",
    "Wallapop (ES)": "Spain", "Milanuncios (ES)": "Spain",
    "Finn.no (NO)": "Norway", "DBA.dk (DK)": "Denmark",
    "Bland.is (IS)": "Iceland", "DoneDeal (IE)": "Ireland",
    "ShopGoodwill (US)": "United States", "GovDeals (US)": "United States",
    "Yad2 (IL)": "Israel", "Avito (RU)": "Russia", "Taobao (CN)": "China",
    "Osta.ee (EE)": "Estonia", "SS.com (LV)": "Latvia",
    "Skelbiu (LT)": "Lithuania", "Kufar (BY)": "Belarus",
    "Bazoš (CZ)": "Czechia", "Bazoš (SK)": "Slovakia",
    "Jófogás (HU)": "Hungary", "Njuškalo (HR)": "Croatia",
    "KupujemProdajem (RS)": "Serbia", "Maltapark (MT)": "Malta",
    "Sahibinden (TR)": "Türkiye", "Bazaraki (CY)": "Cyprus",
    "Allegro (PL)": "Poland", "Mercado Libre (MX)": "Mexico",
    "Trade Me (NZ)": "New Zealand",
    # OLX: per-domain labels built in search_olx_direct
    "OLX (pl)": "Poland", "OLX (pt)": "Portugal", "OLX (ua)": "Ukraine",
    "OLX (ro)": "Romania", "OLX (bg)": "Bulgaria",
    "OLX (kz)": "Kazakhstan", "OLX (uz)": "Uzbekistan",
}

def _default_location(site, location):
    """The location to store for a listing: the one the site provided when
    present, else the marketplace's home country for unambiguous
    single-country sites, else ''."""
    loc = str(location or "").strip()
    if loc:
        return loc
    return _SITE_DEFAULT_LOCATION.get(str(site or "").strip(), "")

# ------------------------------------------------------- ship-to country
# The user's country: applied automatically as an eBay Browse-API
# deliveryCountry filter whenever set, and used by the optional per-listing
# "ships to me" page check. Aliases are lowercase forms that appear in eBay's
# shipping section across its language sites.
_COUNTRY_META = {
    "United States": ("US", ("united states", "usa", "u.s.", "vereinigte staaten",
                             "états-unis", "etats-unis", "estados unidos",
                             "stati uniti", "verenigde staten")),
    "United Kingdom": ("GB", ("united kingdom", "great britain", "vereinigtes königreich",
                              "royaume-uni", "reino unido", "regno unito")),
    "Germany": ("DE", ("germany", "deutschland", "allemagne", "alemania", "germania")),
    "France": ("FR", ("france", "frankreich", "francia")),
    "Netherlands": ("NL", ("netherlands", "niederlande", "pays-bas", "países bajos",
                           "paesi bassi", "nederland")),
    "Belgium": ("BE", ("belgium", "belgien", "belgique", "bélgica", "belgio", "belgië")),
    "Austria": ("AT", ("austria", "österreich", "autriche")),
    "Switzerland": ("CH", ("switzerland", "schweiz", "suisse", "suiza", "svizzera")),
    "Sweden": ("SE", ("sweden", "schweden", "suède", "suecia", "svezia", "sverige")),
    "Denmark": ("DK", ("denmark", "dänemark", "danemark", "dinamarca", "danimarca",
                       "danmark")),
    "Norway": ("NO", ("norway", "norwegen", "norvège", "noruega", "norvegia", "norge")),
    "Finland": ("FI", ("finland", "finnland", "finlande", "finlandia", "suomi")),
    "Iceland": ("IS", ("iceland", "island", "islande", "islandia", "ísland")),
    "Ireland": ("IE", ("ireland", "irland", "irlande", "irlanda")),
    "Italy": ("IT", ("italy", "italien", "italie", "italia")),
    "Spain": ("ES", ("spain", "spanien", "espagne", "españa", "spagna")),
    "Portugal": ("PT", ("portugal", "portogallo",)),
    "Poland": ("PL", ("poland", "polen", "pologne", "polonia", "polska")),
    "Czechia": ("CZ", ("czechia", "czech republic", "tschechien", "tchéquie",
                       "chequia", "cechia")),
    "Slovakia": ("SK", ("slovakia", "slowakei", "slovaquie")),
    "Hungary": ("HU", ("hungary", "ungarn", "hongrie", "hungría", "ungheria",
                       "magyarország")),
    "Romania": ("RO", ("romania", "rumänien", "roumanie", "românia")),
    "Croatia": ("HR", ("croatia", "kroatien", "croatie", "hrvatska")),
    "Serbia": ("RS", ("serbia", "serbien", "serbie", "srbija")),
    "Greece": ("GR", ("greece", "griechenland", "grèce", "grecia")),
    "Cyprus": ("CY", ("cyprus", "zypern", "chypre", "chipre")),
    "Malta": ("MT", ("malta", "malte",)),
    "Estonia": ("EE", ("estonia", "estland", "estonie")),
    "Latvia": ("LV", ("latvia", "lettland", "lettonie", "letonia")),
    "Lithuania": ("LT", ("lithuania", "litauen", "lituanie", "lituania")),
    "Türkiye": ("TR", ("türkiye", "turkey", "türkei", "turquie", "turquía")),
    "Israel": ("IL", ("israel", "israël", "israele")),
    "Canada": ("CA", ("canada", "kanada",)),
    "Australia": ("AU", ("australia", "australien", "australie")),
    "New Zealand": ("NZ", ("new zealand", "neuseeland", "nouvelle-zélande")),
    "Japan": ("JP", ("japan", "japon", "japón", "giappone")),
}

# Canonical country name per 2-letter ISO code (from _COUNTRY_META), so eBay's
# item-location codes ("US", "DE", …) render as full names — with the United
# States shown as "USA" (Ferf's preference) rather than "United States".
_ISO2_DISPLAY = {iso2: name for name, (iso2, _al) in _COUNTRY_META.items()
                 if iso2}

# every spelled-out / coded form the US arrives in (eBay code, the domestic
# fallback, hand-typed variants), folded to one comparison key
_US_LOCATION_FORMS = {"us", "usa", "united states",
                      "united states of america", "america"}

# The UK is stored several ways too: eBay renders "United Kingdom", Facebook
# markets emit the bare label "UK" (its ISO code is GB, not UK, so the generic
# 2-letter path below never catches it). Fold them all to one display form so
# a UK eBay row and a UK Facebook row don't read differently in the same table.
_UK_LOCATION_FORMS = {"uk", "gb", "united kingdom", "great britain",
                      "u k", "g b"}

def _display_location(loc):
    """Normalize the results-table Location cell so one country always reads
    the same way. The United States — stored variously as eBay's 'US' code or
    the 'United States' domestic fallback — always shows 'USA'; any other bare
    2-letter ISO country code shows its full country name. Full names, and
    names that carry city detail ('France (WASSY)'), pass through unchanged."""
    s = str(loc or "").strip()
    if not s:
        return s
    key = s.lower().replace(".", "").replace(",", "").strip()
    if key in _US_LOCATION_FORMS:
        return "USA"
    if key in _UK_LOCATION_FORMS:
        return "United Kingdom"
    if len(s) == 2 and s.upper() in _ISO2_DISPLAY:
        return _ISO2_DISPLAY[s.upper()]
    return s
