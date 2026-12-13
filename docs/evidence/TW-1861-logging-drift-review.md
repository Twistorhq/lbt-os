# TW-1861 logging-drift review (TW-801 trigger)

Prepared by Twistor Holdings LLC

Trigger: audit-trail storage change. Compliance routing audit moves
from process memory to the compliance_routing_audit Supabase table
in production; in-memory elsewhere.

Coverage: append-only insert, no update or delete path in the store;
append failure raises through route(), so no routing result exists
without its audit record. List is org-scoped by the router
(auth.org_id), newest-N semantics matched to the in-memory store.
No secrets, credentials, or homeowner money data enter the record;
credential evidence carries provider credential metadata already in
the TW-1851 record shape. RLS enabled on the table; service role is
the only writer. Retention and export policy remain pre-launch
calls for Angela and counsel, named in the readiness doc.

Rex triage requested on TW-1861 before merge.
