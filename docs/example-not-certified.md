# Example run: 12772 Griggs St (registered, not certified)

Real output from `uv run rental_check.py "12772 Griggs St"` on 2026-12-12 (claude-sonnet-5-5, 8 Tavily calls, 48s).

## Live activity log
```
→ City data: Checking Detroit's live rental lists for '12772 Griggs St'
→ City data: ❌ Registered as a rental, but NO active Certificate of Compliance
→ Claude: Reasoning about what to look up next
→ Tavily search: Detroit certificate of compliance rental tenant rent escrow eviction  [detroitmi.gov]
→ Tavily search: Detroit rent escrow program launch tenants  [bridgedetroit.com, outliermedia.org, freep.com, detroitnews.com, cbsnews.com, clickondetroit.com, planetdetroit.org, michiganlegalhelp.org]
→ Tavily search: Detroit tenant complaint rental inspection BSEED free legal help  [detroitmi.gov]
→ Claude: Reasoning about what to look up next
→ Tavily extract: https://detroitmi.gov/news/how-detroits-new-rental-compliance-plan-will-help-residents-find-safer-quality-housing, https://detroitmi.gov/departments/buildings-safety-engineering-and-environmental-department-bseed/bseed-divisions/property-maintenance/tenant-rental-property/rental-certificate
→ Tavily search: Detroit rent escrow program tenants apply Human, Homeless and Family Services 2026  [detroitmi.gov]
→ Claude: Reasoning about what to look up next
→ Tavily search: Detroit rental escrow process and application tenants  [detroitmi.gov]
→ Tavily search: Detroit rent escrow program new launch tenants landlord certificate of compliance  [bridgedetroit.com, outliermedia.org, planetdetroit.org, freep.com, detroitnews.com]
→ Claude: Reasoning about what to look up next
→ Tavily extract: https://detroitmi.gov/node/98556
→ Claude: Reasoning about what to look up next
→ Done: 8 Tavily calls · 48s · claude-sonnet-5-5
```

## Answer

# ❌ Registered as a rental, but NO active Certificate of Compliance

## What this means for you
The city's open data shows 12772 Griggs St was registered as a rental on 2026-04-29 (record REG2026-02428). It shows no active Certificate of Compliance. Registering alone does not make a rental legal. The property must also pass an inspection ([BSEED](https://detroitmi.gov/departments/buildings-safety-engineering-and-environmental-department-bseed/bseed-divisions/property-maintenance/tenant-rental-property/rental-certificate-3)). A "not found" can also be wrong, because address formats differ and data can lag. Check the city's [rental compliance map](https://detroitmi.gov/webapp/rental-map) too.

## Your next 3 steps
1. **Double-check the status.** Search your address on the [city rental compliance map](https://detroitmi.gov/webapp/rental-map). Ask your landlord for a copy of the certificate. The lookup data was last updated 2026-12-12 ([open data](https://data.detroitmi.gov/datasets/detroitmi::active-residential-certificates-of-compliance/about)).
2. **Report it to the city.** File a complaint online at [DetroitMI.gov/TenantSupport](https://detroitmi.gov/TenantSupport). The city says complaints are ranked by how serious the problem is ([City of Detroit](https://detroitmi.gov/news/how-detroits-new-rental-compliance-plan-will-help-residents-find-safer-quality-housing)). Describe any safety problems, such as heat, plumbing or electrical. You can also use the "File a Rental Complaint" link on the [BSEED rental page](https://detroitmi.gov/departments/buildings-safety-engineering-and-environmental-department-bseed/bseed-divisions/property-maintenance/tenant-rental-property).
3. **Get free legal help before you change how you pay rent.** If you get an eviction notice or court papers, call 866-313-2520 or go to detroitevictionhelp.org ([City of Detroit](https://detroitmi.gov/news/mayor-announces-3-point-eviction-prevention-program-eviction-process-begins-resume)). That page is older, so confirm the number is still current. Detroit's Right to Counsel gives free lawyers to tenants facing eviction in 36th District Court if their income is up to twice the federal poverty level ([Office of Eviction Defense](https://detroitmi.gov/departments/law-department/office-eviction-defense-right-counsel)). The [city tenant page](https://detroitmi.gov/departments/buildings-safety-engineering-and-environmental-department-bseed/bseed-divisions/property-maintenance/tenant-rental-property) also lists United Community Housing Coalition and Lakeshore Legal Aid.

## Watch out
- **Rent and escrow:** City law says that without a certificate, the owner cannot collect rent directly. The tenant pays rent into escrow instead. If the owner gets no certificate in 90 days, the escrowed rent goes back to the tenant, minus a bank fee. It repeats every 60 days after that. If the owner gets a certificate, the owner gets the escrowed rent ([ordinance text](https://detroitmi.gov/sites/detroitmi.localhost/files/2025-03/Final%20Rental%20Ordinance%20as%20passed%2010.29.24%20%281%29.pdf)). The ordinance also says it does not allow eviction of an existing tenant, and tenants keep the right to stay. Do not just stop paying rent. Talk to a lawyer first and keep proof of every payment.
- **Escrow program status is unclear.** The city's [escrow page](https://detroitmi.gov/node/98556) only mentions a November 2025 public meeting on proposed rules. It gives no application steps or start date. In June 2026, the [Free Press](https://www.freep.com/story/news/local/michigan/detroit/2026/06/08/when-michigan-renters-can-legally-withhold-rent-over-repairs/89835689007) said the program was still being reworked and was expected "by summer." I found no confirmation that it is running now. Ask the city or a legal aid group before relying on it. The 36th District Court takes escrow payments only if there is a court case and an escrow order. Renters can also set up their own account ([Free Press](https://www.freep.com/story/news/local/michigan/detroit/2026/06/08/when-michigan-renters-can-legally-withhold-rent-over-repairs/89835689007)).
- **Courts may not check the certificate for you.** A tenants group sued 36th District Court in July 2026, saying judges often look at certificate status only if the renter raises it ([Free Press](https://www.freep.com/story/news/local/michigan/detroit/2026/07/08/detroit-court-sued-for-how-it-handles-evictions/90709509007)). If you go to court, tell the judge and your lawyer that there is no certificate. This is not legal advice.

## Sources
- https://data.detroitmi.gov/datasets/detroitmi::active-residential-certificates-of-compliance/about
- https://detroitmi.gov/news/how-detroits-new-rental-compliance-plan-will-help-residents-find-safer-quality-housing
- https://detroitmi.gov/webapp/rental-map
- https://detroitmi.gov/TenantSupport
- https://detroitmi.gov/departments/buildings-safety-engineering-and-environmental-department-bseed/bseed-divisions/property-maintenance/tenant-rental-property/rental-certificate
- https://detroitmi.gov/departments/buildings-safety-engineering-and-environmental-department-bseed/bseed-divisions/property-maintenance/tenant-rental-property/rental-certificate-3
- https://detroitmi.gov/departments/buildings-safety-engineering-and-environmental-department-bseed/bseed-divisions/property-maintenance/tenant-rental-property
- https://detroitmi.gov/sites/detroitmi.localhost/files/2025-03/Final%20Rental%20Ordinance%20as%20passed%2010.29.24%20%281%29.pdf
- https://detroitmi.gov/node/98556
- https://detroitmi.gov/departments/law-department/office-eviction-defense-right-counsel
- https://detroitmi.gov/news/mayor-announces-3-point-eviction-prevention-program-eviction-process-begins-resume
- https://www.freep.com/story/news/local/michigan/detroit/2026/06/08/when-michigan-renters-can-legally-withhold-rent-over-repairs/89835689007
- https://www.freep.com/story/news/local/michigan/detroit/2026/07/08/detroit-court-sued-for-how-it-handles-evictions/90709509007
