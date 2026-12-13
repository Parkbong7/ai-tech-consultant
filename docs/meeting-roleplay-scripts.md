# Meeting-to-Scope Role-Play Scripts (`docs/meeting-roleplay-scripts.md`)

> **Transparency Note**: These are written role-play transcripts for testing, evaluation, and live demos of the Meeting-to-Scope pipeline (`data/samples/meetings/sample_discovery_meeting.json` and `sample_follow_up_meeting.json`). **No audio or video recordings exist in the repository.**

---

## Discovery Meeting 1 (`mtg-001`): Northstar Business Directory — WordPress Migration & Redirects
- **Participants**: Alice Chen (Client VP), David Park (AI Tech Consultant)
- **Focus**: Native migration, SEO preservation, light branding, future CRM integration, open SSO question.
- **Script**:
  - **David**: Thanks for joining today, Alice. What are your main goals for launching on Brilliant Directories?
  - **Alice**: First, we are migrating 8,500 existing business listings from WordPress, so we must import members and a 3-level category hierarchy via CSV without losing SEO rankings.
  - **David**: Got it. Any URL changes during migration?
  - **Alice**: Yes, roughly 300 legacy URLs are changing, so we need 301 permanent redirects set up cleanly.
  - **David**: Any custom branding or email needs?
  - **Alice**: We want custom CSS overrides for our header and footer, plus support@northstardir.com configured on our custom domain. Also, we'd love an integration with our internal HubSpot CRM later if possible, though that's nice-to-have for Phase 2. One open question on our side is whether we need SSO for member logins.

---

## Discovery Meeting 2 (`mtg-002`): HarborHealth Practitioner Network — Paid Tiers, Search Filters & Email Auth
- **Participants**: Dr. Priya Nair (Operations Director), David Park (AI Tech Consultant)
- **Focus**: Recurring Stripe billing, custom search/filtering configuration, SPF/DKIM deliverability, unsupported EHR sync.
- **Script**:
  - **David**: Welcome, Dr. Nair. Walk us through what your practitioner directory needs for launch.
  - **Priya**: We need two paid membership plans billed monthly and annually using Stripe, where premium practitioners can list up to five clinic locations while basic members list one.
  - **David**: How should patients search for practitioners?
  - **Priya**: Visitors need search filtering by specialty, insurance accepted, and ZIP code radius. Also, our automated welcome emails keep landing in spam on old tools, so we must configure custom domain email authentication like SPF and DKIM properly.
  - **David**: Any external system integrations required in Phase 1?
  - **Priya**: We want real-time two-way patient appointment sync with our Epic EHR database, and we are still undecided whether directory listings should appear publicly before manual admin approval.

---

## Discovery Meeting 3 (`mtg-003`): MetroChamber Alliance — Multi-Chapter Portal, Events & Mobile App Ambiguity
- **Participants**: Marcus Brooks (Executive Director), Elena Ortiz (Program Manager), David Park (AI Tech Consultant)
- **Focus**: Paid event ticketing/coupons, member verification, unsupported native mobile app / custom SAP ledger export.
- **Script**:
  - **David**: Marcus and Elena, what are the top priorities for MetroChamber's new directory?
  - **Marcus**: Local chambers host weekly networking events, so members need to publish events and offer discount promo codes on paid ticket checkouts.
  - **Elena**: We also want a badge system to verify active chamber members and let paid sponsors display banner ads across category pages.
  - **David**: Are there any custom engineering or mobile expectations?
  - **Marcus**: Right now web mobile responsiveness is mandatory, though our board asked about launching a dedicated offline-capable iOS and Android app synced with our SAP ERP general ledger. We aren't sure yet whether SAP needs automated nightly SFTP exports or just manual CSV billing reports.

---

## Follow-Up Meeting (`mtg-001-fu`): Northstar Directory — Mid-Sprint Scope Review
- **Linked Baseline**: Discovery Meeting 1 (`mtg-001` / saved baseline proposal `PROP-EVAL-BASE-001`)
- **Participants**: Alice Chen (Client VP), David Park (AI Tech Consultant)
- **Tests**: Unchanged items, modified requirement (redirect count expansion), newly added configuration (member CSV fields / spam protection), removed requirement (custom domain email moved in-house), and out-of-scope custom ask (native mobile app).
- **Script**:
  - **David**: Alice, thanks for the mid-sprint check-in. Let's review any changes to our agreed Phase 1 scope.
  - **Alice**: The 8,500-listing CSV migration and custom CSS header/footer branding remain unchanged—keep those on track.
  - **David**: Understood. What changed around redirects or email setup?
  - **Alice**: Two updates there: first, our marketing team audited older blog permalinks, so our 301 redirect list grew from 300 URLs to 1,200 URLs. Second, our IT team already set up support@northstardir.com on Google Workspace directly, so please remove custom domain email DNS setup from your scope.
  - **David**: Any new features needed before launch?
  - **Alice**: Yes—we want Google reCAPTCHA anti-spam protection enabled on public member signup forms, and our CEO asked if we can add a standalone native iOS mobile app with push notifications inside this Phase 1 sprint.
