# coinsurance-check

Check made-up commercial property claim worksheets for coinsurance, deductible order, and agreed-value arithmetic.

[![Checks](https://github.com/bde-labs/coinsurance-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/coinsurance-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing on your own files
uvx --from git+https://github.com/bde-labs/coinsurance-check coinsurance-check path/to/claim.json

# Or install as a CLI command
pipx install git+https://github.com/bde-labs/coinsurance-check
coinsurance-check path/to/claim.json

# Or clone the repository and run on a bundled sample
git clone https://github.com/bde-labs/coinsurance-check.git && cd coinsurance-check
python3 -B -m coinsurance_check samples/claim.json
```

The bundled sample exits 0:

```
samples/claim.json A coinsurance info: ratio 1/2 (coinsurance), payable 19750.00
samples/claim.json B coinsurance info: ratio 1 (coinsurance), payable 60100.00
samples/claim.json C coinsurance info: ratio 9/10 (agreed), payable 180000.00
samples/claim.json L3 agreed-value-inflation info: agreed value in force, proportion 9/10
samples/claim.json D coinsurance info: ratio 1 (coinsurance), payable 110000.00
samples/claim.json L4 agreed-value-inflation info: inflation guard adds 4800.00 to limit 150000.00
samples/claim.json E coinsurance info: ratio 2/3 (coinsurance), payable 13333.33
samples/claim.json F coinsurance info: ratio 2/3 (coinsurance), payable 26666.67
samples/claim.json claim coinsurance info: total payable 409850.00, replacement cost released 20000.00
files: 1, errors: 0, warnings: 0
```

An offline engineering checker and teaching aid for made-up commercial property claim worksheets, restated in our own words from the standard building and personal property coverage form (section letters only; no form text is copied). It is not insurance, coverage or legal advice. All data is synthetic. Standard library only, Python 3.9 or newer, no network.

## Run

```
python3 -B -m coinsurance_check CLAIM.json [CLAIM.json ...]
bash check
```

Output is one line per finding: `<claim> <item|limit|claim> <check-id> <severity>: <message>`, then `files: N, errors: X, warnings: W`. Exit 1 if any `error`, 0 otherwise, 2 for bad input (one stderr line `error: <file>: <reason>`; money must be a decimal string, so a float literal exits 2).

## Claim

`form_edition` (only `CP0010-1012`), `occurrence_date`, `deductible` (once per occurrence), `items`, `limits`, `policy_expiry`, `lender_profile` (`none`, `fannie_mf` or `fannie_sf`, the last with an `application_date`) and `stated` (every key optional). See `samples/claim.json`.

## Checks

1. `coinsurance` (F.1): the penalty applies only when value times the percentage is more than the limit; the ratio is limit divided by that product, kept as an exact fraction. A blanket limit uses the total value and total loss of the items it covers, and its payable is shared by loss. Payable is the ratio times the loss, minus the deductible, capped at the limit. A stated ratio that is only a rounded copy of the exact one is a `warn`; a payable more than 0.005 away is an `error`.
2. `deductible-order` (D): the ratio comes first, then the deductible, then the limit cap. Losses to separately limited items are not combined; the deductible is used up once per occurrence, in item order. It flags a deductible taken before the ratio and a deductible taken again.
3. `agreed-value-inflation` (G.1, G.2): from `limit_start_date` to the earlier of the agreed-value expiry and the policy expiry, coinsurance is off and the ratio is limit divided by agreed value (never above 1). After that, coinsurance applies again. An inflation guard adds limit times its percentage times days since `limit_start_date` divided by 365 to the limit.
4. `replacement-cost` (E.7, E.6, G.3 and lender rules): the actual cash value part is paid first. The extra is the least of limit, replacement cost and amount spent, minus the actual cash value and any remaining occurrence deductible, and needs the coinsurance to be met, a repair date and a notice date within 180 days of the loss. A repair costing 2,500 or less needs neither a repair date nor notice. A building vacant for more than 60 days is paid at 85 percent (including any released replacement-cost holdback). `fannie_mf` wants no coinsurance clause or an agreed amount of at least 100 percent of insurable value, and building limits of at least 100 percent (one building) or 90 percent (several). `fannie_sf` applications before 2026-03-18 need building limits of at least 80 percent of insurable value; later ones only note whether the buildings are on a replacement cost basis. Deductible caps are not checked.

Out of scope: business income, ordinance or law, flood, CAM, DSCR, premium rating, later form editions and state endorsements.

## Contributing

Bug reports and sanitized fixtures are welcome. Open an [issue](https://github.com/bde-labs/coinsurance-check/issues) or start a [discussion](https://github.com/bde-labs/coinsurance-check/discussions). Run `bash check` from the repository root to verify all tests offline.
