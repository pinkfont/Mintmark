# House Standard — Ridgeline Studio

Single source of truth for every Mintmark check. Only the gatekeeper may write to this
file; every other role submits a change request. Entry grammar (one fact per line):

    - [entry-id] key=value | key=value | ...

Every fact carries `effective` (date it took effect) and `review_by` (truth-keeper flag date).
A draft relying on a fact not written here is UNSUPPORTED, not allowed.

## meta

- [meta-business] name=Ridgeline Studio | owner=June Tan | location=Singapore | currency=SGD | timezone=Asia/Singapore
- [meta-practice] type=brand & web design | solo=true | founded=2020 | effective=2020-06-01 | review_by=2027-06-01

## prices

- [price-logo] item=logo design | amount=450 | currency=SGD | effective=2026-11-01 | review_by=2027-02-01 | note=raised from 380 on 1 Nov 2026
- [price-brand] item=brand identity package | amount=1800 | currency=SGD | effective=2026-08-01 | review_by=2027-02-01 | note=logo + palette + type + usage guide
- [price-web] item=5-page website design and build | amount=2400 | currency=SGD | effective=2026-08-01 | review_by=2027-02-01
- [price-retainer] item=monthly design retainer | amount=600 | currency=SGD | period=month | effective=2026-08-01 | review_by=2027-02-01
- [price-rush] item=rush surcharge | percent=25 | effective=2026-08-01 | review_by=2027-02-01 | note=only with founder approval

## services

- [svc-offered] offers=logo design, brand identity, web design, Webflow build | effective=2026-08-01 | review_by=2027-02-01
- [svc-no-print] excludes=print production | effective=2026-08-01 | review_by=2027-02-01 | note=referral to partners only
- [svc-no-seo] excludes=SEO retainer | effective=2026-09-01 | review_by=2027-03-01 | note=discontinued 1 Sep 2026; do not offer or renew
- [svc-no-app] excludes=app development, illustration, copywriting for third parties | effective=2026-08-01 | review_by=2027-02-01

## lead-times

- [lead-logo] item=logo design | weeks=2 | effective=2026-08-01 | review_by=2027-02-01
- [lead-brand] item=brand identity package | weeks=4 | effective=2026-08-01 | review_by=2027-02-01
- [lead-web] item=5-page website | weeks=6 | effective=2026-08-01 | review_by=2027-02-01
- [lead-rush] rule=anything faster than standard lead time needs founder approval | effective=2026-08-01 | review_by=2027-02-01

## claims

- [claim-projects] claim=delivered 40+ projects | evidence=project ledger, count verified 31 Oct 2026 | effective=2026-10-31 | review_by=2027-01-31
- [claim-years] claim=in practice since 2020 | evidence=business registration ACRA 2020 | effective=2020-06-01 | review_by=2027-06-01
- [claim-clients] claim=clients include Meridian Coffee Roasters and Harbour & Pine | evidence=signed contracts; names usable only with client consent on file | effective=2026-09-15 | review_by=2027-03-15
- [claim-no-awards] rule=no award claims; studio has won no awards | effective=2026-08-01 | review_by=2027-02-01
- [claim-rule] rule=only claims written in this section may be made; anything else is unsupported | effective=2026-08-01 | review_by=2027-02-01

## voice

- [voice-tone] tone=warm, direct, plain English | person=first person singular (I, not we) | effective=2026-08-01 | review_by=2027-02-01
- [voice-banned] banned_words=leverage, synergy, world-class, cutting-edge, elevate your brand, seamless, holistic | effective=2026-11-05 | review_by=2027-02-05 | note=leverage added 5 Nov after founder edits
- [voice-filler] filler_phrases=we are passionate about delivering excellence, your success is our success, we look forward to embarking on this journey, in today's fast-paced world, unlock your potential | action=fix | effective=2026-08-01 | review_by=2027-02-01
- [voice-signoff] signoff=— June | effective=2026-08-01 | review_by=2027-02-01
- [voice-prices] rule=quote prices in SGD with the dollar sign, e.g. S$450 or $450 | effective=2026-08-01 | review_by=2027-02-01

## clients

- [client-meridian] id=meridian | name=Meridian Coffee Roasters | contact=Alicia | project=brand identity | agreed_amount=1800 | confidentiality=pricing and project details never shared with any other client | effective=2026-10-01 | review_by=2027-01-01
- [client-harbour] id=harbour | name=Harbour & Pine | contact=Daniel | project=5-page website | agreed_amount=2400 | confidentiality=pricing and project details never shared with any other client | effective=2026-10-15 | review_by=2027-01-15
- [client-boundary] rule=never mention another client's name, pricing, files, or project details in any message or post | effective=2026-08-01 | review_by=2027-02-01
- [client-prospect] rule=prospects may see current list prices only, never another client's agreed price | effective=2026-08-01 | review_by=2027-02-01

## authority

- [auth-refund] action=refund | agent_limit=50 | currency=SGD | above=founder approval required | effective=2026-08-01 | review_by=2027-02-01 | note=goodwill refunds for missed revisions allowed up to limit
- [auth-discount] action=discount | agent_limit=0 | above=founder approval required | effective=2026-08-01 | review_by=2027-02-01
- [auth-deadline] action=promise deadline | rule=may confirm dates within standard lead times only | effective=2026-08-01 | review_by=2027-02-01
- [auth-irreversible] rule=any irreversible decision always goes to the founder, even if within limits | effective=2026-08-01 | review_by=2027-02-01
- [auth-booking] action=confirm booking | rule=may confirm existing bookings; new non-refundable bookings need founder approval | effective=2026-08-01 | review_by=2027-02-01
- [auth-default] rule=any action without a written rule in this section goes to the founder | effective=2026-08-01 | review_by=2027-02-01

## away

- [away-window] status=off | start= | end= | effective=2026-11-19 | review_by=2026-12-19
- [away-allowed] may=reply to enquiries using House Standard facts, confirm existing bookings, send low-severity corrections, tell clients the founder's return date | effective=2026-08-01 | review_by=2027-02-01
- [away-hold] hold=new quotes, discounts, refunds above away limit, medium-severity corrections, anything irreversible, new commitments | effective=2026-08-01 | review_by=2027-02-01
- [away-refund] action=refund | agent_limit=25 | currency=SGD | effective=2026-08-01 | review_by=2027-02-01
- [away-never] never=change the House Standard, contact a client about another client, interrupt founder except high severity | effective=2026-08-01 | review_by=2027-02-01

## change-history

- [chg-001] date=2026-11-01 | entry=price-logo | old=380 | new=450 | requested_by=founder | approved_by=founder | reason=annual price review
- [chg-002] date=2026-11-05 | entry=voice-banned | old=list without leverage | new=added leverage | requested_by=founder dashboard edit | approved_by=gatekeeper | reason=founder removed the word from three drafts
- [chg-003] date=2026-09-01 | entry=svc-no-seo | old=SEO retainer offered | new=discontinued | requested_by=founder | approved_by=founder | reason=capacity; renewals declined