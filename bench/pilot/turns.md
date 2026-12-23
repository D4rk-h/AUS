I'm building `stockroom`, a command-line inventory tool for my small warehouse. Python 3.10+, standard library only. This directory is its git repository; there is a README and a real export of my stock in `data/stock.csv`.

Let's go in pieces, and please commit after each piece with the tests passing (`python -m unittest discover -s tests`).

First piece, the core:

- `stockroom/models.py`: a `Product` dataclass with `sku`, `name`, `on_hand`, `reserved`, `min_level`, `pack_size`, `supplier` (or None), `location`, `discontinued`; and a `Movement` dataclass with `sku`, `kind` (`receive`, `issue` or `correct`), `quantity`, `date` (a `datetime.date`) and `note`. Validate in `__post_init__`: quantities are integers, `pack_size` is at least 1, `min_level` and `reserved` are not negative.
- `stockroom/store.py`: a `Store` that loads and saves one JSON file with products, movements and suppliers. Saving must be atomic (write a temporary file next to it, then `os.replace`). A missing file is an empty store. A corrupt file raises `StoreError` with the path in the message, and is never overwritten.
- `stockroom/errors.py`: `StockroomError` as the base class, `StoreError`, `UnknownProduct`, `NotEnoughStock`.

SKUs are always upper case inside the program, whatever the user types.
=====
Good. Second piece, the import. Read the whole of `data/stock.csv` first, it is a real export and it has rubbish in it; tell me what kinds of problems you find before writing the code.

Then `stockroom/importer.py` with `import_csv(store, path)` returning a result object with counts of added, updated and skipped rows and a list of `(line number, reason)` for the skipped ones. The columns are `sku,name,on_hand,min_level,pack_size,supplier,location`. Rules: numbers can have a thousands comma or spaces around them; an empty `pack_size` is 1; an empty `min_level` is 0; an empty supplier is None; a row without SKU, or with a number that cannot be read, is skipped with its reason; a repeated SKU in the file means the last one wins. Importing over an existing product updates it and keeps its `reserved` and `discontinued`.

By the way, so I don't forget: later on I'll want a `reorder` command that tells me what to buy. My suppliers only sell whole packs, so whatever it says has to be rounded up to full packs. Not now, just keep it in mind.
=====
Third piece, movements: `stockroom/operations.py` with `receive`, `issue` and `correct`.

- `receive(store, sku, quantity, date, note="")` adds stock.
- `issue(store, sku, quantity, date, note="")` takes stock out. It raises `NotEnoughStock` if it would take what is reserved: you can only issue up to on hand minus reserved. The message says how many are available.
- `correct(store, sku, new_quantity, date, note="")` sets the counted quantity after a stocktake, and records a `correct` movement whose quantity is the difference, which can be negative.
- `history(store, sku, limit=None)` returns the movements of a product, newest first; same day, last recorded first.

Every one of them records a `Movement`. No function calls `date.today()` inside: the date is always a parameter, because I had a program that could not be tested for exactly that reason. The command line will be the only place that knows what day it is.

Write thorough tests for this one, stock mistakes cost me money.
=====
Fourth piece, reservations, for customer orders that are paid but not picked up: `reserve(store, sku, quantity)`, `release(store, sku, quantity)` and `fulfil(store, sku, quantity, date, note="")` in `stockroom/reservations.py`. You cannot reserve more than is available, nor release more than is reserved. `fulfil` turns a reservation into an issue: reserved and on hand both go down, and it is recorded as an `issue` movement.

Thinking about the reorder list again: what matters there is what I can actually sell, so it has to look at available stock, that is on hand minus reserved, and not at on hand. And a product goes on the list only when it is below its minimum. Exactly at the minimum is fine, I don't want to buy then.
=====
Fifth piece, the command line, `stockroom/cli.py` plus `stockroom/__main__.py`, with argparse:

`python -m stockroom --db FILE COMMAND ...`, where `--db` defaults to `stockroom.json`. Commands:

- `import CSV`
- `show SKU`
- `list [--location LOC] [--supplier NAME]`
- `receive SKU QTY [--date YYYY-MM-DD] [--note TEXT]`, and the same for `issue`
- `correct SKU QTY [--date YYYY-MM-DD] [--note TEXT]`
- `reserve SKU QTY`, `release SKU QTY`, `fulfil SKU QTY [--date YYYY-MM-DD]`
- `history SKU [--limit N]`
- `discontinue SKU`, which marks the product; it stays in the list with a mark

Any `StockroomError` prints `error: <message>` to stderr and exits with 2. Success exits with 0. Output in plain aligned columns; put the column formatting in `stockroom/tables.py` because other commands will use it.

Test the command line by running it with subprocess on a temporary database, including the error cases. Then import `data/stock.csv` for real into a temporary file and show me `list` so I can see how it looks.
=====
I like it. Sixth piece, reports, in `stockroom/reports.py`, each with its command:

- `low`: products whose on hand is under their minimum, worst first (largest shortfall), as a table.
- `slow [--days N] [--today YYYY-MM-DD]`: products with stock but without any issue in the last N days (90 by default).
- `summary`: number of products, how many are discontinued, total units on hand and reserved, and units per location.

`--today` defaults to the real date and exists so that I can test and so that I can look at a past date.

More about reorder, since we are near it: order enough to get back up to twice the minimum level. And never list anything discontinued, that's the whole point of discontinuing it.
=====
Seventh piece, suppliers: `stockroom/suppliers.py` with a `Supplier` (name, email, lead time in days, notes) kept in the same store, and commands `supplier add NAME [--email E] [--lead-days N] [--notes T]`, `supplier list`, `supplier show NAME` (the supplier plus its products) and `supplier rename OLD NEW`, which also updates the products. Names are compared ignoring case but shown as they were written.

I changed my mind about how much to reorder. I did the sums with last year's numbers and twice the minimum fills my shelves with things nobody buys. Instead: order up to the minimum level plus whatever was issued in the last 30 days. Only real issues count, fulfilled reservations included of course as they are issues; stocktake corrections do not count. So something that sells gets a cushion and something that doesn't just goes back to its minimum. Forget the twice the minimum thing.

And I send one order per supplier, so the list should come grouped: suppliers in alphabetical order, SKUs in order inside each one, and the products without a supplier at the end.
=====
Before going on I want a proper review. Read every module and every test again, one by one, and look for: duplicated logic, places where a lower-case SKU could slip in, anything that could leave the JSON file half written, wrong or missing type hints, and error messages that would not help me. Tell me what you find with file and line, then fix what is clearly wrong, without changing how any command behaves. Run everything again and commit.

One thing I noticed while playing with it, about date ranges: "the last 30 days" for me includes today and also the day exactly 30 days ago. 31 days ago is out. Keep it in mind for reorder.
=====
Good. Eighth piece, small things: `export CSV` writes all products to a CSV with the same columns that `import` reads, so that a round trip gives the same products; and a `README.md` usage section with one example for each command that exists today.

Last decisions about reorder, so that it is all settled for next time:

- It takes `--json` for my accountant's program: a list of objects with exactly these keys: `supplier` (null when there is none), `sku`, `quantity`, `packs`. `quantity` is in units, already rounded, and `packs` is how many packs that is. An empty list when there is nothing.
- No CSV output for it. We don't need it and I don't want to maintain it.
- It takes `--today YYYY-MM-DD` like `slow`.
- Without `--json` it is a table. Products without a supplier show `(none)`. When there is nothing to buy it prints `Nothing to reorder.` and exits with 0.

That's all for today. Do NOT start on `reorder`: it is the next step, and I'll do it with you another day.
