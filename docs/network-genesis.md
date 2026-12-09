# Network genesis and root recovery

The network principal is the existing, case-sensitive network ID. For this deployment the principals are `hyperme.sh` and `s3r.ch`. Each has one signed genesis. Replicate and back up that record, its admitted history, and the history head with the network. On restore, resolve the current root by replaying the history for the same principal. A rotated key is expected.

## Signed records

The following JSON fields define version 1 of the network record format. Every record carries `v: 1`, `kind`, `principal`, and an explicit signed `alg`. The principal follows the User network ID grammar, one to 255 ASCII characters matching `[A-Za-z0-9][A-Za-z0-9._:/-]*`. For every record after genesis, `seq` is the next positive sequence number and `prevId` is the ID of the previous admitted record. Sequence zero is genesis. Key fields are canonical unpadded base64url coordinates `x.y`. The trusted founder and break-glass keys are P-384 (48 bytes per coordinate). Ordinary root keys may be P-256 (32 bytes per coordinate) or P-384; the network-admin cancellation signer remains P-256.

| Kind | Additional signed fields, in order | Signature fields and authority |
| --- | --- | --- |
| `network-genesis` | `rootKey, policy` | `sig` by the independently trusted founding public key for this network and environment |
| `network-rotate` | `seq, prevId, nextKey` | `sig` by the current root and `nextSig` by the successor |
| `network-recovery` | `seq, prevId, nextKey, nextPolicy` | `sig` by the break-glass key in the **current** policy |
| `network-cancel` | `seq, prevId, pendingId, signer, subject` | `sig` by `signer`, authorized by User for the network when admitted |

The signing input consists of UTF-8 fields, each prefixed by its byte length as an unsigned 32-bit little-endian integer. Begin with `sociacl-network-chain-v1`, kind, principal and `alg`, then append the fields in the table's order. Encode sequence numbers as unsigned decimal with no leading zero. IDs are lowercase hexadecimal SHA-256 of the signing input. `ES384` means P-384 ECDSA over SHA-384 with compact 96-byte r||s; `ES256` means P-256 ECDSA over SHA-256 with compact 64-byte r||s. Both require low-S, unpadded base64url. Genesis and break-glass recovery require ES384; admin cancellation uses ES256. Ordinary rotations use the one declared algorithm for both signatures, each against its own key and identical bytes. A missing or unknown algorithm, or a mismatch among algorithm, key curve or signature, is invalid. This revision does not admit a post-quantum co-signature. Reject duplicate JSON members, extra fields, invalid keys, malformed signatures and unsupported record versions. Existing SociACL owner-rotation record bytes, floors and device epochs retain their existing meaning.

A policy object has four fields. Encode them as four successive strings in this order.

| Field | Encoding |
| --- | --- |
| `v` | Positive integer policy version in unsigned decimal |
| `kind` | Policy type name |
| `parameter` | Public string parameter for the kind |
| `fallback` | Policy type name for fallback |

The v0 deployments use policy version 1, kind `founding-organization-break-glass`, the Fyber Labs break-glass public key as the parameter, and `freeze-until-out-of-band-proof` as fallback. A standalone freeze uses the freeze kind, empty parameter and the same fallback. The format also carries `offline-recovery-code`, `guardian-threshold` and future kinds. Their parameters are opaque public data. They parse and confer no recovery or policy-change authority in v0. Unrecognized policy versions or fallback combinations likewise confer no authority. Private recovery codes never belong in a policy.

For `nextPolicy`, encode a null value as one string `0`. Encode a replacement as `1` followed by its four policy fields. A pending record always names the root that will be current when it takes effect. To change policy alone, name the current root. An ordinary root rotation cannot alter the policy.

## Verification and the public wait

1. Start with the expected network principal and the trusted public key for genesis issuance. Verify genesis, including the root and the entire recovery policy. Selecting a trust key from an incoming record would allow a different issuer to claim the same network.
2. Replay the complete admitted history in sequence. Check the principal, predecessor, signatures and authority for each transition. Reject missing links, forks and a history that omits the previously stored head at its recorded sequence. An identical admission retry returns the existing result. A fork never wins by arrival order on restore.
3. Admit a break-glass request against the current policy. ACL sets `recordedAt` in Unix seconds when the record becomes publicly readable. The public interval is **[recordedAt, recordedAt + 259200)**. A signer-supplied time cannot start it. Only one recovery can be pending for a network. An ordinary authorized rotation during the wait extends the journal and preserves the pending notice.
4. During the interval, accept a cancel only for that exact pending record ID and principal. Verify the cancel signature and check that the signed subject matches the authenticated submitter and currently administers the named network through User. Persist the decision with the cancel at admission so restore can replay it after the admin's role changes. A successful cancel leaves the current root and policy in place.
5. At the deadline an uncancelled request makes its named root and optional policy effective in the same chain. Apply that transition before checking any record admitted at or after the deadline. Replaying the same admitted records at the same time gives the same result. At that instant a cancel is too late.
6. Apply the strongest rule of the **current** policy to a policy amendment. For the Fyber policy this means the current break-glass signature, the full public interval, and no valid cancel. A proposed weaker policy cannot authorize itself. With no usable break-glass authority, recovery freezes pending out-of-band identity proof. v0 defines no automatic unfreeze or alternate signature path.

Public keys suffice to verify record signatures. For current state, readers also need the authoritative history, admission times and admitted admin decisions. A valid prefix viewed in isolation cannot establish the absence of a cancel. ACL serializes conflicting admissions, advances the durable head with the records, and restores these facts together.

## Consumer contract

- **SociACL** owns the canonical encoder, public-key verifier, state transitions and shared Rust/TypeScript wire vectors.
- **ACL** owns enrollment, the ordered journal, trusted admission facts and the authoritative public notice. Admit each change against the committed head.
- **User** owns current network-admin authority for the authenticated cancel signer and network. A former admin, an inactive identity or an admin of another network cannot cancel.
- **Portal** displays the signed records, network, admission time, deadline and outcome to signed-out visitors. It offers cancellation during the wait to current admins. ACL and User enforce the decision on submission.
- **Infra** creates and uses the environment's non-exportable Fyber break-glass key through the CI deploy identity in Key Vault. The signing lane records a verified genesis for each named network before production owner binding. First enrollment obtains its founding public key through that trusted lane. Restore uses the original public founding key and the replicated chain.

Tennessee Windage falls outside this deployment. Service-key issuance continues to use current network-admin authority.
