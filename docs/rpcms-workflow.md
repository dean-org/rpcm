<!--
Plain-text extraction of
docs/RPCMS on OpenG2P Gen 2 Build Understanding and Workflow.docx
(supplied by the user, 2026-11-13). The .docx is the source of record; this
file exists so the workflow is greppable and diffable alongside the code.
Tables are rendered between [TABLE] / [/TABLE] markers.
-->

RPCMS on OpenG2P Gen 2: Build Understanding and Workflow
Refugee Partnership Coordination & Monitoring System.
1. The requirement
In settlements like Bidibidi (Yumbe District), many NGOs and agencies give aid using separate spreadsheets. Some households receive the same aid twice (double-dipping), some areas are missed, and national reports are late.
RPCMS brings all partners, projects and assistance records onto one platform so that:
Compliant partners: only verified partners with a signed digital MoU can run projects.
Privacy-safe authentication: every refugee is checked with UNHCR ProGres v4 (Yes/No only) without exposing personal data.
No double-dipping: before aid is handed over, the system checks across all partners for the same aid in the same cycle.
End-to-end traceability: field officers record distributions and surveys offline, and national dashboards update automatically.
2. Design rules we agreed on
RPCMS records assistance. It does not make payments. Partners deliver aid through their own channels.
ProGres v4 is used for authentication only. RPCMS receives Yes/No, a reference and a time. No refugee profile is copied.
ID renewal is done in ProGres, not in RPCMS. RPCMS only reminds, books and closes the request.
All partners' assistance sits in one shared ledger, so duplicates can be found.
Field work continues offline and syncs later. ProGres authentication itself needs a connection.
RPCMS is a new build on Gen 2. We reuse business knowledge from the existing MOWSA system, not its Gen 1 code.
3. Gen 2 modules and what each does

[TABLE]
  | Gen 2 module | Responsibility in RPCMS | Examples from the demo |
  | Registry | Refugee household register, NGO partner register and compliance, assistance activity log, surveys, ID renewal requests, record deduplication | Mary Poni (UGA-00423318, household of 5, ID expiry 31 Oct 2026); Nile Hope Uganda; Self-Reliance Index 31 to 54 |
  | PBMS | Programs and monthly cycles, project budget and donor tracking, eligibility and duplicate rule, entitlements, field distribution and offline sync | Cash-for-Food PRJ-BDB-2026-022, UGX 1.2 bn, 1,800 households, UGX 150,000 per month |
  | Master Data Service | Settlement and zone hierarchy, service points, sector and assistance codes | Yumbe, Bidibidi, Zones 1 to 5; Points A, B and C |
  | Superset | National dashboard and reports | Active partners, verified events, duplicates flagged, coverage by settlement |
[/TABLE]

In simple terms: Registry holds the records, PBMS runs the programmes and assistance, Master Data supplies locations and codes, and Superset shows the results.
4. Workflow at a glance
Build type: Configure = set up in OpenG2P. Integrate = connect an external system with an adapter. Custom = new development.

[TABLE]
  | # | Step | Main module | Build type | Status |
  | 1 | Verify partner | Registry | Configure + Integrate (URSB, NGO Bureau) | Clear |
  | 2 | Sign MoU | Registry, partner profile | Configure + Integrate (UGPass) | Needs clarification |
  | 3 | Set up project and funding | PBMS, Master Data | Configure + Integrate (AMP) + Custom (overlap check) | Needs clarification |
  | 4 | Verify refugee | Registry, field app | Integrate (ProGres v4) | Clear |
  | 5 | Check duplicates | PBMS rules | Custom (cross-partner rule, referral) | Needs clarification |
  | 6 | Record handover, offline sync | PBMS field agent, activity log | Configure + Custom | Needs clarification |
  | 7 | ID expiry follow-up | Registry | Configure + Custom (appointments) | Clear |
  | 8 | Self-reliance survey | Registry | Configure | Clear, index to agree |
  | 9 | Dashboards and national reports | Superset | Configure + Integrate (AMP, NIMES) | Clear |
[/TABLE]

5. Detailed workflow
Step 1: Verify the partner
Process: The NGO registers and submits organisation details, registration number, operating permit and proposed locations. RPCMS checks URSB (legal registration) and the NGO Bureau (valid permit, and that Yumbe is covered). If both pass, the partner is marked compliant and the permit expiry date is monitored. In Gen 2: The NGO partner register in Registry holds the organisation profile and identifiers. A scheduled notification alerts the partner before the permit expires (60 days in the demo). To build: Two connectors, one for URSB and one for the NGO Bureau.
Doubts to clarify:
Do URSB and the NGO Bureau offer an interface we can call, or must an officer check them manually first?
Step 2: Sign the MoU (needs clarification)
Process: The programme team prepares the MoU between OPM and the NGO. Three signatories (Settlement Commandant, NGO Country Director, Commissioner for Refugees) sign through UGPass, and each organisation applies an e-Seal. The signed document carries a verification QR code and is kept with the programme record. The signed MoU locks the project budget (UGX 1.2 bn). In Gen 2: The MoU is attached to the programme or partner record with a status: Draft, Awaiting signatures, Signed. To build: A UGPass connector for signing, e-Seals and QR verification.
Doubts to clarify:
Can OPM and the NGOs get UGPass organisation accounts and e-Seals, and which signing interface has NITA-U approved?
Does RPCMS generate the MoU, or only receive the signed copy?
What does "locks the project budget" mean in the system: no project before signing, and no budget edits after?
Step 3: Set up the project and funding (needs clarification)
Process: After the MoU is signed, the project is created in PBMS and linked to its donor funding record in AMP (UGX 1.2 bn commitment, UGX 300M disbursed in Q1, 1,800 households at UGX 150,000 per month). Delivery points come from Master Data. If another NGO already serves a point, RPCMS flags it. In the demo, Nile Hope moves from Zone 4 Point B (West Nile Relief Partners) to Point C.
In Gen 2: Programme, budget and targets in PBMS; settlements, zones and service points in Master Data. To build: An AMP connector, and the overlap check against other partners' service points.
What is AMP? The Aid Management Platform, run by the Ministry of Finance, Planning and Economic Development (MoFPED). It records the donor aid commitments and disbursements entering Uganda. RPCMS links each project to its AMP record (in the demo, AMP-UG-2026-00731) and sends back the quarterly spending, so money can be tied to delivery.
Doubts to clarify:
Does AMP offer an interface RPCMS can use, and is it read-only or two-way?
Which identifier links a project to its AMP record?
What counts as an overlap: same service point, same zone, or a distance? Who resolves it?
Step 4: Verify the refugee
Process: At the distribution point, the field officer scans the ID card (for example UGA-00423318) and captures the biometric. ProGres v4 returns YES or NO, a transaction reference and a time. Nothing else is returned or stored. In Gen 2: The ProGres ID is stored as an identifier in Registry. PBMS supplies the approved entitlement for that household. To build: A ProGres v4 authentication connector.
Doubts to clarify:
Which ProGres v4 interface and biometric method (face or fingerprint) are available?
What happens if ProGres cannot be reached at the distribution point?
Who approves the partner's beneficiary list that the entitlement is taken from?
Step 5: Check for duplicate assistance
Process: Before handover, PBMS checks the central ledger across all partners for the same household, the same assistance type and the same cycle. No match: proceed (Mary Poni). Match: block the handover and refer the case for review (household UGA-00419907 already received UGX 150,000 from another partner on 2 March, so UGX 150,000 is saved).
In Gen 2: All projects share one PBMS, so each household has one record across partners. The check compares household, assistance type and cycle. To build: The cross-partner rule and a small referral workflow for flagged cases.
Doubts to clarify:
What is the "same assistance type" and the "same cycle" if partners use different cycles?
Who reviews a flagged case, and how fast?
Step 6: Record the handover and sync offline (needs clarification)
Process: After the duplicate check passes, the partner records the assistance: household reference, partner, location and GPS, date and officer (example record DST-NHU-0305-00214). If the connection drops after authentication, the record is saved on the device and synced later (214 records in the demo).  In Gen 2: PBMS field agent and the assistance activity log in Registry. To build: Field capture with offline storage and sync. Records are for tracking only, with no payment.
Doubts to clarify:
Is the field tool a Gen 2 field agent, an ODK form or a new mobile app?
How does the duplicate check work offline, since unsynced records are invisible to other devices?
What evidence is required at handover: GPS only, photo or signature?
Step 7: ID expiry and service follow-up
Process: A scheduled check finds IDs close to expiry and sends an SMS. The refugee can request a service or an appointment (for example, an ID renewal appointment at the OPM Bidibidi office). OPM renews the card in ProGres, then closes the request in RPCMS. In Gen 2: Scheduled SMS reminders and the request record in Registry. To build: A light module for service requests and appointments. Closing is manual unless a completion feed is agreed with UNHCR.
Doubts to clarify:
Will UNHCR send a "renewal completed" signal, or does the OPM officer close the request manually?
Which services can be booked through the appointment feature?
Step 8: Self-reliance survey
Process: Enumerators collect household answers offline (food sources, income, school attendance, savings groups) and sync when connected. Results are compared by round and used for the agreed indicators. In Gen 2: Survey table in Registry; survey responses can be brought in with the ODK importer.
Doubts to clarify:
What is the Self-Reliance Index formula, and who owns it?
Which indicators go to NIMES from the survey?
Step 9: Dashboards and national reports
Process: OPM headquarters reviews partner compliance, assistance delivered, duplicates flagged, coverage and partner performance. Quarterly expenditure is sent to AMP and the agreed indicators to NIMES. In Gen 2: Superset dashboards over programme data. To build: AMP and NIMES submission connectors, based on each system's interface specification.
What is NIMES? The National Integrated Monitoring and Evaluation System, run by OPM. It tracks progress on Uganda's National Development Plan (NDP IV). RPCMS sends it quarterly indicators drawn from the surveys and assistance records .
Doubts to clarify:
Are the AMP and NIMES interface specifications available?
Who approves the figures before a quarterly submission?
7. External systems

[TABLE]
  | System | Owner | Purpose | Needed before we can connect |
  | UNHCR ProGres v4 | UNHCR and OPM | Yes/No authentication, no personal data | Authentication API, biometric method, data-sharing agreement |
  | UGPass | NITA-U | Digital signing, e-Seals, QR verification | Organisation onboarding, signing API approval |
  | URSB | Government registry | Verify legal registration | Approved verification API |
  | NGO Bureau | Ministry of Internal Affairs | Verify permit and operating area | Approved API or data exchange |
  | AMP | Ministry of Finance (MoFPED) | Funding link, quarterly expenditure | Integration spec, agreed project and funding identifiers |
  | NIMES | OPM | Quarterly indicators for NDP IV | Submission interface, indicator mapping |
[/TABLE]

Each system needs its own approval, data contract, error handling and test environment.
AMP in plain words: the Aid Management Platform (MoFPED) records donor aid commitments and spending. RPCMS links each project to its AMP record and reports quarterly expenditure back.
NIMES in plain words: the National Integrated M&E System (OPM) tracks progress on the national development plan (NDP IV). RPCMS sends it quarterly indicators from surveys and assistance records.
8. Existing system: MOWSA (Gen 1) and what we reuse
MOWSA is the existing system, a Gen 1 OpenG2P customisation on Odoo. It provides local programme and beneficiary management but not the RPCMS workflow.
What MOWSA already has:
Service provider records with CSO number
Regions, zones, woredas, client types and support master data
Programme and contract fields
Beneficiary membership in programmes
Eligibility and lifecycle actions (dropout, reunification, adoption, permanent care, independence)
Local entitlement and payment workflow
Social Registry and PBMS as two separate Odoo services
What is new for RPCMS (built on Gen 2): URSB and NGO Bureau checks, UGPass e-MoU, ProGres authentication, AMP funding link, duplicate-assistance prevention, offline field recording, ID expiry follow-up, self-reliance surveys, national dashboards, AMP and NIMES reporting.
What we reuse as ideas, not code:
Service provider record becomes the NGO partner register.
Region, zone and woreda master data becomes settlement and zone master data.
Programme and beneficiary membership become projects and household enrolment.
9. Points to clarify before building
Marked in our analysis

[TABLE]
  | Step | Question | Why it matters |
  | 2 | Can OPM and NGOs be onboarded to UGPass as organisations with e-Seals, and which signing API has NITA-U approved? | Without it the e-MoU cannot be built |
  | 2 | Who signs, in what order, and does RPCMS generate the MoU or only receive the signed copy? | Decides the approval workflow |
  | 2 | What does "locks the budget" mean in the system: no project until signed, and no budget edits after? | Defines the project status rules |
  | 3 | Which identifier links an RPCMS project to its AMP record, and is AMP read-only or two-way? | Needed for funding link and expenditure return |
  | 3 | What is an overlap: same service point, same zone, or a distance? Who resolves it? | Defines the overlap check |
  | 6 | Is the field tool a Gen 2 field agent, an ODK form or a new mobile app? | Decides the offline build approach |
  | 6 | How does the duplicate check work offline, given unsynced records are invisible to other devices? | Risk of duplicates inside the sync window |
  | 6 | What evidence is required at handover (GPS only, photo, signature)? | Defines the record fields |
[/TABLE]

Other open points
Duplicate rule: what counts as the same assistance type and the same cycle, if partners use different cycles?
ProGres: API, biometric methods, response codes and availability. Does UNHCR agree to send a renewal-completed signal?
Self-reliance index: agreed formula and the 18 NIMES indicator definitions.
Distribution lists: who approves a partner's beneficiary list, since RPCMS does not copy ProGres data?
Gen 2 version: confirm that the features we rely on (field agent, notifications, ODK importer, cross-programme rules) exist in the target release.
10. Build plan

[TABLE]
  | Phase | Work | Outcome |
  | 1. Registry and Master Data | Settlements, zones, service points; refugee household register, NGO partner register, survey table, assistance activity register | Data foundation |
  | 2. PBMS programme and duplicate rule | Cash-for-Food programme, monthly cycles, UGX 150,000 entitlement, cross-partner eligibility rule | Programme and duplicate check working |
  | 3. Field capture, surveys, alerts | Distribution and survey forms for field agents, SMS reminders for ID expiry | Offline-capable field workflow |
  | 4. Connectors and dashboard | Mock APIs for the six external systems, then real connectors as approvals arrive; national dashboard | End-to-end demo, then production path |
[/TABLE]

