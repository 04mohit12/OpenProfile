# Sample Pair Manager: rules for any client

For the selectable rules in OpenProfile, and as a checklist in Pair Manager.

MDM's own Pair Manager has no rules. It shows two records and stores Yes, No or Maybe.

This is the list the selectable rules are built from. `docs/design-pair-review.md` says how the app works today, and wins where the two differ. All examples here are made up. A client's name, values and column names belong in its client profile, which is never committed.

The rules have three layers:

1. **General rules (G)** work on field types, so they apply to any file and any entity.
2. **Entity presets (P, O, V, E, A, R, L)** add detail for common entities. They run first. The G rules always stay on underneath and decide only what the preset leaves undecided; no preset rule turns a G rule off.
3. **Client profile** holds everything that changes by client: column mapping, placeholder values, words to remove and ID formats. No client value belongs in the rule code.

**Status**

- **App: SOP n**: in the app, as that rule of the rule list. "App" alone: part of how values are compared.
- **Switch, off**: in the app as a proposed rule with this ID, off until the reviewer turns it on. Not confirmed against the SOP.
- **App: general**: in the app as a general rule with this ID, on from the start. Not confirmed against the SOP, and the screen says so. It decides every pair of an entity without a preset. For Person the SOP rules decide every pair (SOP 14 takes what is left), so it never gets there.
- **Log**: comes from a client's data quality log, written here in general form. Not in the app yet, unless it also says Switch.
- **Confirm**: proposed. Not in the app yet, unless it also says Switch; it will start switched off. Check it against the client's SOP before switching it on. Where the app gives another result today, the status says so.

If a rule here differs from the client's SOP, the SOP wins.

## Order of checks

1. Clean the values (C rules).
2. Check for wrong entity and joint names (S rules).
3. Run the entity preset, then the G rules for pairs it leaves undecided. IDs come before name, date, contact and address.
4. If one strong ID agrees and another strong ID differs, suggest Maybe. A different passport, licence or voter ID does not count: those documents get reissued.
5. If rules conflict and the SOP does not cover it, suggest Maybe.
6. If no rule fires, suggest Maybe with the reason "not enough information".

"Name agrees" means the same name after cleaning, allowing for word order, initials and small spelling differences.

## C. Clean the values first

| ID | Rule | Status |
|---|---|---|
| C1 | Blank on either side is not a mismatch. Leave that field out. | App |
| C2 | Treat the placeholder IDs and phone numbers in the client profile as blank | App: client profile |
| C3 | Treat the placeholder dates in the client profile as blank | App: client profile |
| C4 | Treat punctuation-only values such as "." or "," as blank, in every field | App |
| C5 | Remove the noise words in the client profile from names | App: the tags in the client profile; add more words there, no switch needed |
| C6 | Remove the noise phrases in the client profile, as whole phrases only | Log. Switch, off |
| C7 | Ignore a salutation at the start of a name. In the middle, MR, MRS or SMT is a joint marker (S3). | App |
| C8 | Keep the relative's name after S/O, D/O or C/O separate from the customer's name. For W/O and H/O, see S4. | App |
| C9 | Compare IDs without spaces, hyphens or case: MH-12 77 equals MH1277 | App (PAN, Aadhaar, passport, licence, voter ID). Customer, employee, vendor, account, card, collateral and GSTIN numbers: Switch, off |
| C10 | Compare phone numbers without country code, on the number of digits in the client profile | App: last 10 digits |
| C11 | Count identical home and mailing addresses as one piece of evidence | App: an address counts once, however many columns agree |
| C12 | Treat gender O as unknown for non-individuals | Log. Switch, off |

## S. Wrong entity and joint names

| ID | Rule | Suggest | Status |
|---|---|---|---|
| S1 | Person record is an internal account or a business (words listed in the client profile) | Maybe, flag "wrong entity" | Log; result to confirm. Switch, off; turns some No answers into Maybe; asked after joint names, HUF and different PANs |
| S2 | HUF compared with an individual | No | App: SOP 1 |
| S3 | Joint name compared with a single holder, even with the same PAN | No | App: SOP 16 |
| S4 | W/O or H/O name compared with the same person alone: genders same or blank | Continue with the normal rules | App |
| S5 | W/O or H/O name compared with the same given name, genders different | No | App: SOP 16 |
| S6 | W/O or H/O name compared with the spouse | No | App: SOP 16 |

## G. General rules by field type

Each column is mapped to one field type. These rules then work for any entity, including ones with no preset.

| Field type | Examples |
|---|---|
| Strong ID | Tax ID, national ID, customer number, employee number, account number |
| Weak ID | Document that can be reissued, or an ID shared by many records |
| Name | Person or business name |
| Date | Date of birth or incorporation |
| Contact | Phone, email |
| Address | Address lines, city, postal code |
| Parent ID | ID of the owner, such as the customer number on an account |

| ID | Rule | Suggest | Status |
|---|---|---|---|
| G1 | Same strong ID, name agrees or there is no name column | Yes | App: general |
| G2 | Same strong ID, but the names do not match | Maybe | App: general |
| G3 | Different valid strong IDs of the same type, except customer, employee and vendor numbers | No | App: general |
| G4 | One strong ID agrees, another strong ID differs. A different passport, licence or voter ID does not count here: it never weakens a match on a strong ID | Maybe | App: general |
| G5 | Only a weak ID differs | Maybe (a conflict, not No on its own) | App: general |
| G6 | Name and date agree, plus contact or address | Yes. For an account, card or collateral: Maybe, Low, because only the owner is the same. Its own number decides: same is Yes, both present and different is No | App: general |
| G7 | Name and contact or address agree, no date or ID to compare | Maybe (Low for an account, card or collateral) | App: general |
| G8 | Name agrees, nothing else to compare | Maybe (Low for an account, card or collateral) | App: general |
| G9 | Name agrees, real dates clearly differ, no ID agrees | No | App: general |
| G10 | Only contact or address agrees, names clearly different. Companies: no shared word once the profile's noise words are left out | No | App: general |
| G11 | Only the parent ID agrees | No | App: general |

**Different numbers of the same kind**

- **Customer, employee and vendor numbers:** a difference is ignored. One person or business can be registered twice.
- **Account, card and collateral numbers:** a difference counts.

## P. Person

Compared fields: name, PAN, date of birth, address, mobile, gender, other IDs (KYC, passport, driving licence, voter ID), email, customer number.

| ID | Rule | Suggest | Status |
|---|---|---|---|
| P1 | Same PAN, name agrees | Yes | App: SOP 9 |
| P2 | Same PAN, names clearly different | Maybe (possible wrong PAN) | App: SOP 5 and 10 |
| P3 | Different valid PANs | No | App: SOP 2 |
| P4 | Same customer number, name agrees | Yes | Confirm. Switch, off; not when the genders or Aadhaar numbers differ |
| P5 | Same customer number, names clearly different | Maybe | Confirm. Switch, off |
| P6 | Same KYC, passport, licence or voter ID, same ID type, name agrees | Yes | Passport: App, SOP 9. The others: Confirm. Switch, off; without it the app also wants the same address or birth date |
| P7 | Same number under two different ID types | Ignore the match | App: different kinds of ID are never compared |
| P8 | Different licence, passport or voter ID | Conflict, not No on its own (documents get reissued) | Confirm. Today SOP 7 gives No for different passports when no ID and no birth date is the same. Switch, off: Maybe instead. Different licence or voter ID never gives No |
| P9 | Same mobile and postal code, name agrees | Yes | App: SOP 12 and 15 |
| P10 | Name and date of birth agree, plus mobile, email or address | Yes | App: SOP 11 |
| P11 | Name and date of birth agree, nothing else to compare | Maybe | Confirm. Today SOP 11 gives Yes, Medium. Switch, off |
| P12 | Name agrees, date of birth differs by a likely typing error (day and month swapped, one digit) | Maybe | Not to be changed yet, being checked. Today one different digit is No, High (SOP 4), and a swapped day and month is neither a match nor a conflict |
| P13 | Name agrees, real dates of birth clearly differ, no ID agrees | No | App: SOP 4 |
| P14 | Same surname, address and date of birth, different given names (twins) | No | App: SOP 6 |
| P15 | Same mobile, email or address, different given names (family) | No | App: SOP 6 |
| P16 | Name agrees, genders are M and F | Maybe | App: SOP 8 and 14 |
| P17 | Name agrees, nothing else to compare | Maybe | App: SOP 14 |
| P18 | Names clearly different, no ID agrees | No | App: SOP 6, for different first names |

## O. Organization

Compared fields: name, date of incorporation, PAN, CKYC, GST and LEI, email, address, phone, exchange client code.

| ID | Rule | Suggest | Status |
|---|---|---|---|
| O1 | Same PAN, CKYC, LEI or exchange client code, name agrees | Yes | Confirm |
| O2 | Same PAN, CKYC, LEI or exchange client code, names clearly different | Maybe | Confirm |
| O3 | Different valid PANs | No | Confirm |
| O4 | Same GSTIN, name agrees | Yes | Confirm |
| O5 | Same PAN, different GSTINs (another state or registration) | Counts as a matching PAN, reason "same PAN, different state registration", so G1, G2 or G4 decides | Confirm. Switch, off; only for entities without a preset. Off: neither the same nor different |
| O6 | Characters 3 to 12 of the GSTIN do not equal the PAN on the same record | Flag a data error, do not trust either ID | Confirm |
| O7 | Two business names share one individual PAN (4th character P) | Maybe | Log; result to confirm |
| O8 | Name and incorporation date agree, plus address, phone or email | Yes | Confirm |
| O9 | Name agrees, incorporation dates differ, no ID agrees | Maybe | Confirm |
| O10 | Name agrees, nothing else to compare | Maybe | Confirm |
| O11 | Only the address, phone or email agrees | No | Confirm |

For names, ignore differences such as PVT LTD and PRIVATE LIMITED or M/S.

## V. Vendor

Compared fields: name, PAN, GST, vendor number, email, address, phone.

| ID | Rule | Suggest | Status |
|---|---|---|---|
| V1 | Same PAN or GSTIN, name agrees | Yes, unless V4 applies | Confirm |
| V2 | Same PAN or GSTIN, names clearly different | Maybe | Confirm |
| V3 | Different valid PANs | No | Confirm |
| V4 | Same PAN, different GSTINs | As O5, the same switch | Confirm |
| V5 | Characters 3 to 12 of the GSTIN do not equal the PAN on the same record | Flag a data error, do not trust either ID | Confirm |
| V6 | Same vendor number, name agrees | Yes | Confirm |
| V7 | Same vendor number, names clearly different | Maybe | Confirm |
| V8 | Different vendor numbers | Ignore (one vendor can be registered twice) | Confirm |
| V9 | Name agrees, plus address, phone or email, no PAN or GSTIN to compare | Yes | Confirm |
| V10 | Name agrees, nothing else to compare | Maybe | Confirm |
| V11 | Only the address, phone or email agrees | No | Confirm |

## E. Employee

Compared fields: name, date of birth, email, address, phone, employee number, login ID, gender. PAN is not compared.

The same employee number is a matching identifier. A different employee number is ignored, as if there were no number to compare: a person who is hired again gets a new one. E3 and E4, which used a different number, are removed; the other IDs stay as they are.

| ID | Rule | Suggest | Status |
|---|---|---|---|
| E1 | Same employee number or login ID, name agrees | Yes | Confirm |
| E2 | Same employee number or login ID, names clearly different | Maybe | Confirm |
| E5 | No ID to compare, name and date of birth agree, plus mobile, email or address | Yes | Confirm |
| E6 | Name and date of birth agree, nothing else to compare | Maybe | Confirm |
| E7 | Name agrees, real dates of birth clearly differ, no ID agrees | No | Confirm |
| E8 | Only the address, phone or email agrees | No | Confirm |

## A. Account

Compared fields: account number, internal account ID, customer number.

| ID | Rule | Suggest | Status |
|---|---|---|---|
| A1 | Same account number or same internal account ID, no conflict between them | Yes | Confirm |
| A2 | One of account number and internal account ID agrees, the other differs | Maybe | Confirm |
| A3 | Only the customer number agrees (one customer, several accounts) | No | Confirm |

## R. Credit card

Compared fields: cardholder name, card account ID, bank account number.

| ID | Rule | Suggest | Status |
|---|---|---|---|
| R1 | Same card account ID, name agrees | Yes | Confirm |
| R2 | Same card account ID, names clearly different (possible add-on card) | Maybe | Confirm |
| R3 | Same bank account number, different card account IDs | No | Confirm |
| R4 | Only the name agrees | No | Confirm |

## L. Collateral

Compared fields: internal account ID, security serial number, customer number, account under lien.

| ID | Rule | Suggest | Status |
|---|---|---|---|
| L1 | Same internal account ID and same security serial number | Yes | Confirm |
| L2 | Same security serial number, different or missing internal account ID | Maybe | Confirm |
| L3 | Same internal account ID, customer number or account under lien, different serial numbers | No | Confirm |

## Country settings

PAN, GSTIN, CKYC and HUF exist only in India. For another country, map its own tax or registration ID as a strong ID and switch off S2, O5, O6, O7, V4 and V5.

## Client profile

One profile per client, a JSON file loaded and saved on the Rules tab. It is never committed.

| Setting | What it holds | Made-up example | In the app |
|---|---|---|---|
| Column mapping | File column to field type | `CUST_TAX_NO` = PAN | Yes |
| Entity | What the pairs are about | Vendor | Yes |
| ID formats | Pattern for a valid ID | PAN: 5 letters, 4 digits, 1 letter | Fixed in the code |
| Placeholder IDs and phones | Values treated as blank | ABCDE1234F, 9876543210 | Yes |
| Placeholder dates | Values treated as blank | 1900-01-01 | Yes |
| Noise words | Removed from names | TESTREC, OLDREC | Yes, as tags |
| Noise phrases | Removed as a whole phrase | COPY OF RECORD | Yes, `names.phrases`, empty; used by C6 |
| Company noise words | Left out before G10 compares two companies | PVT, LTD, INDIA, M/S, &, ENTERPRISES | Yes, `companyNoise` |
| Wrong-entity words | Flag a non-person record | PETTY CASH, SUNDRY ITEMS | Yes, `wrongEntity`, empty; used by S1 |
| Joint and relation markers | Used by S3 to S6 | AND, &, JT, W/O, H/O | Yes |
| Phone digits | Digits to compare | 10 | Fixed in the code |
| Rules on or off | Choices for this client | From the client's SOP | Yes |

Thresholds are not part of these rules. They must be worked out again for each client and entity from its own reviewed pairs.

The compared fields listed under each entity are examples. A client's algorithm may compare different fields, so check its mapping first.
