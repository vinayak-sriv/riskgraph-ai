# PR pilot selection protocol (pr-pilot-selection-v1, draft)

Everything here is fixed and recorded before any RiskGraph scan of a selected
record, so the tool cannot influence which changes get labelled.

1. **Repositories.** The team names the repositories. Each must be a public
   Spring Boot application under a licence that permits analysis, pinned by
   commit. Forks and projects generated from the same template share one
   `repository_group`.
2. **Split first.** Repository groups are assigned to `development` or `final`
   before any commit is sampled, using a fixed seed recorded in the manifest.
   No group appears in both splits.
3. **Sampling mined commits.** From each repository, list non-merge commits in
   a fixed date window that change `.java` files under `src/main`. Draw two
   strata with the recorded seed:
   - security-relevant: a changed line in production Java (`src/main/java`)
     mentions an authorization annotation, filter-chain configuration
     (`SecurityFilterChain`, `HttpSecurity`, `permitAll`, `authorizeRequests`,
     `authorizeHttpRequests`) or a controller mapping annotation. Matches only
     in test files do not count. The exact rule is `HISTORY_RULE` in
     `tools/labeling/eligibility_facts.py`;
   - other: everything else.
   Security-relevant commits are oversampled so benign changes include more
   than formatting. Strata sizes are recorded; results are reported per
   stratum.
4. **Mutations.** Every mutation, in both splits, is created and its patch
   stored under `patches/<record id>.patch` (SHA-256 recorded) before labelling
   starts, so labels can be finished by Dec 3. What waits for the freeze is the
   RiskGraph scan of final-split records, not the review material. Operator
   names never appear on labelling sheets.
5. **Selection manifest.** The seed, date window, strata (rule, population,
   sampled count) and every repository group's split are stored in a selection
   manifest (`tools/labeling/selection.schema.json`) together with the record
   manifest's SHA-256. Sheets are generated only when that hash matches and
   every record passes its schema; the selection manifest's own SHA-256 goes in
   the work log. Records are never removed afterwards; a record that cannot be
   labelled stays in with `INSUFFICIENT_CONTEXT` or a recorded exclusion reason.
