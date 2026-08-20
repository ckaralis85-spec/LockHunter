"""Currencies, as marketplaces actually write them.

A price arrives as whatever the seller's site rendered - 'US $12.00',
'249 kr', '12 000 Ft', '3400 yen', 'zl 45'. These two tables are what turns
that into a code: _CUR_CODES for the ISO forms that appear in JSON-LD and
eBay markup, _CUR_SYMBOLS for what is printed on the page, longest first so
'US $' wins over '$'.

Everything that reads them joins them here in a later phase.
"""


_CUR_CODES = {"USD", "EUR", "GBP", "JPY", "SEK", "DKK", "NOK", "CHF", "PLN",
              "CZK", "AUD", "CAD", "NZD", "ILS", "RUB", "CNY", "HKD", "HUF",
              "RON", "BRL", "INR", "MXN", "SGD", "ZAR", "UAH", "ISK", "BGN",
              "RSD", "TRY", "BYN", "KZT", "UZS"}

_CUR_SYMBOLS = [  # longest first so "US $" wins over "$"
    ("US $", "USD"), ("AU $", "AUD"), ("CA $", "CAD"), ("C $", "CAD"),
    ("A$", "AUD"), ("NZ$", "NZD"), ("HK$", "HKD"), ("R$", "BRL"),
    ("zł", "PLN"), ("Kč", "CZK"), ("грн", "UAH"), ("₴", "UAH"),
    ("Ft", "HUF"), ("₺", "TRY"), ("TL", "TRY"), ("лв", "BGN"),
    ("lei", "RON"), ("дин", "RSD"), ("din", "RSD"), ("руб", "RUB"),
    ("Fr.", "CHF"), ("円", "JPY"), ("元", "CNY"),
    ("€", "EUR"), ("£", "GBP"), ("¥", "JPY"),
    ("₪", "ILS"), ("₽", "RUB"), ("₹", "INR"), ("$", "USD"),
]
