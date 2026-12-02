# Route repairs to a bundle vendor

Use the existing `route_repair_request` tool with an exact workshop. A bundle
vendor returns `routing_outcome: bundle_queue`. No new work order is created.
An empty work-order list is a valid queue result. Read the repair request after
an unknown outcome before another attempt. Existing role, tenant, scope,
consent, and revocation rules apply.

Only an explicit request to a selected shop receives priority and a requested
mark. Automatic routing keeps normal ranking. `create_admin_bundle` accepts
`requested_vendor_id` as the destination organization. It is independent of
`pricing_vendor_id`. The API owns the queue, ranking, eligibility and binding;
these client changes do not deploy the API or publish a package.

## Asigna reparaciones a un proveedor de paquetes

publican un paquete.
