---
name: component-alfa-rpar-as3340ad
description: "Resolve the exact ALFA RPAR AS3340AD voltage controlled oscillator chip (LCSC C9900110722): identity, order codes, pins, limits, project nets and open checks. Use whenever AS3340AD, its footprint, a substitution or bring-up is relevant."
---

# AS3340AD evidence owner

Run `pnpm circuit:check`, read every local JSON record, and cite fact/source IDs with conditions and exact locators. Keep each record aligned with its inventory line and direct-routing fixture. Preserve `SOURCE UNAVAILABLE`, `UNSOURCED` and `NEEDS BENCH`; never replace exact-orderable evidence with memory, family data or same-name vendor data. A datasheet does not qualify procurement, physical fit or the circuit.

## Human component reference

- [rec-as3340ad](/docs/components/records/as3340ad/): ALFA RPAR AS3340AD (SOIC-16, 150 mil)

See the [component catalog](/docs/components/catalog/) and [cross-component rules](/docs/components/integration/). The generated pages project only records selected in `circuit/publication/selection.json`; these JSON files remain the evidence source.

## Open review points

- The listing is a JLCPCB consignment code with stock 0: the customer has to buy and send the chip.
- The data sheet says that frequency stability can improve when about VCC/3 is connected to pin 9 (soft sync). This is a bench option; the net VTRI already carries that voltage.
- Build the core with the DIP version of the chip on a breadboard before any board is ordered.
