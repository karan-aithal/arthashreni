# Email route for fund holdings (V35)

Goal: have each AMC email you its monthly portfolio, so you can save the attachment into `data/imports/inbox/` yourself. Nothing here is automated, and the agent cannot do these steps for you: it must never see passwords or OTPs (invariant 3), and the email address must be yours.

**Why this should work (from searches on 2026-11-22; not read from the current rule text).** SEBI circulars, as summarised by search, say an AMC must email the scheme portfolio, monthly and half-yearly, within 10 days of the period end to unitholders who have a registered email address, and publish it on its website and AMFI's in a downloadable spreadsheet. The revised SEBI (Mutual Funds) Regulations 2026 were notified 14 Jan 2026 and I did not confirm that these circulars carried over. If no email arrives, use step 5.

## Steps

1. **List your folios.** For each AMC (PPFAS, Quant, Nippon India, UTI, DSP) note the folio number. They are on your CAS or the order confirmations. For Zerodha Coin funds they are in Coin under the fund's details.
2. **Find who keeps each folio's records.** Each AMC uses one registrar (CAMS or KFintech). The name is on your statement. I did not verify which registrar serves which AMC, so check each one.
3. **Set your own email on each folio, online.** You choose the scheme and folio, enter the new email, and confirm it with an OTP sent to that address. Entry points (from a Paytm Money article; confirm on the site):
   - CAMS: `https://www.camsonline.com/Investors/Service-requests/Updation_Email_Id_or_Mobile_No/Update-email`
   - KFintech: `https://mfs.kfintech.com/investor/Transact/ChangeFolioEmail`
   - MFCentral (run by both registrars) also offers email updates for folios on either.
   - Zerodha Coin: see Zerodha's help article "I want to update my email address" at `https://help.zerodhafundhouse.com/support/solutions/articles/84000388959`.
4. **Rules to know.** AMFI requires the address to belong to you or a family member, not a distributor. A shared address may be flagged and need fixing. One forum post said CAMS demat-held folios were harder to update than KFintech's (anecdotal).
5. **If no portfolio email arrives about 12 days after month end:** write to the AMC's investor-service address asking for the month-end portfolio as a spreadsheet. PPFAS says on its site that an electronic copy is free on request, and DSP's scheme document says unitholders can ask for a copy. Keep the reply as your record of what the AMC allows.
6. **Make one mail rule.** Create a filter in your own mail account that labels these emails (for example `portfolios`). You still save the attachment by hand. An opt-in read-only IMAP job (Part G3) is planned but not built.
7. **Save and import.** Put the file in `data/imports/inbox/`. If it is a password-protected PDF, the password is yours and is never stored. Then prepare the CSV described in the README and run `holdings import`.

## What not to do
- Do not send the agent your OTPs, passwords or mailbox access.
- Do not log in to any portal on the agent's behalf (invariant 3).
- Do not forward these files to anyone: some AMC terms bar redistribution.
