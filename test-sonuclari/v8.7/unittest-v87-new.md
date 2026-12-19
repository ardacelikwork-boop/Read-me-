# unittest-v87-new (V8.7)

Ham çıktı, değiştirilmeden aktarıldı: `08-test-sonuclari/unittest-v87-new.txt`

```text
test_audit_append_only (test_v87.AuditExport.test_audit_append_only) ... ok
test_note_with_pii_is_redacted_in_audit (test_v87.AuditExport.test_note_with_pii_is_redacted_in_audit) ... ok
test_redaction (test_v87.AuditExport.test_redaction) ... ok
test_report_html_noindex_and_escaped (test_v87.AuditExport.test_report_html_noindex_and_escaped) ... ok
test_snapshot_has_no_personal_refs (test_v87.AuditExport.test_snapshot_has_no_personal_refs) ... ok
test_bootstrap_only_once (test_v87.Auth.test_bootstrap_only_once) ... ok
test_customer_account_can_never_be_staff (test_v87.Auth.test_customer_account_can_never_be_staff) ... ok
test_no_or_bad_token_is_401_and_audited (test_v87.Auth.test_no_or_bad_token_is_401_and_audited) ... ok
test_only_owner_adds_staff (test_v87.Auth.test_only_owner_adds_staff) ... ok
test_operator_cannot_approve_rollback_or_import_apply (test_v87.Auth.test_operator_cannot_approve_rollback_or_import_apply) ... ok
test_token_hash_only_in_db (test_v87.Auth.test_token_hash_only_in_db) ... ok
test_viewer_cannot_edit (test_v87.Auth.test_viewer_cannot_edit) ... ok
test_capacity_full (test_v87.Cards.test_capacity_full) ... ok
test_full_flow (test_v87.Cards.test_full_flow) ... ok
test_lost_does_not_issue_replacement (test_v87.Cards.test_lost_does_not_issue_replacement) ... ok
test_parallel_reserve_unique_serials (test_v87.Cards.test_parallel_reserve_unique_serials) ... ok
test_phone_and_one_card_rules (test_v87.Cards.test_phone_and_one_card_rules) ... ok
test_pool_100_synthetic_masked (test_v87.Cards.test_pool_100_synthetic_masked) ... ok
test_refs_masked_for_non_owner (test_v87.Cards.test_refs_masked_for_non_owner) ... ok
test_release_owner_only_with_reason (test_v87.Cards.test_release_owner_only_with_reason) ... ok
test_reserved_number_never_reassigned (test_v87.Cards.test_reserved_number_never_reassigned) ... ok
test_synthetic_codes_refused_in_production (test_v87.Cards.test_synthetic_codes_refused_in_production) ... ok
test_wrong_customer_goes_to_review (test_v87.Cards.test_wrong_customer_goes_to_review) ... ok
test_dry_run_then_apply (test_v87.Import.test_dry_run_then_apply) ... ok
test_expired_plan (test_v87.Import.test_expired_plan) ... ok
test_invalid_rows_listed (test_v87.Import.test_invalid_rows_listed) ... ok
test_no_apply_without_dry_run_or_with_wrong_hash (test_v87.Import.test_no_apply_without_dry_run_or_with_wrong_hash) ... ok
test_product_changed_after_dry_run (test_v87.Import.test_product_changed_after_dry_run) ... ok
test_source_sku_column_refused (test_v87.Import.test_source_sku_column_refused) ... ok
test_bad_shop_name_refused (test_v87.Isolation.test_bad_shop_name_refused) ... ok
test_other_shop_sees_nothing_and_token_does_not_cross (test_v87.Isolation.test_other_shop_sees_nothing_and_token_does_not_cross) ... ok
test_member_view (test_v87.MemberOps.test_member_view) ... ok
test_atomic_no_partial_write_on_error (test_v87.Products.test_atomic_no_partial_write_on_error) ... ok
test_invalid_values_rejected_and_audited (test_v87.Products.test_invalid_values_rejected_and_audited) ... ok
test_missing_cost_stays_unknown_not_zero (test_v87.Products.test_missing_cost_stays_unknown_not_zero) ... ok
test_parallel_edits_one_wins (test_v87.Products.test_parallel_edits_one_wins) ... ok
test_rollback_forward_only_and_repeatable (test_v87.Products.test_rollback_forward_only_and_repeatable) ... ok
test_source_sku_immutable (test_v87.Products.test_source_sku_immutable) ... ok
test_two_admins_same_version_second_is_stale (test_v87.Products.test_two_admins_same_version_second_is_stale) ... ok
test_verified_needs_source_and_date_not_future (test_v87.Products.test_verified_needs_source_and_date_not_future) ... ok
test_approve_demo_never_live_and_activate_always_refused (test_v87.Rules.test_approve_demo_never_live_and_activate_always_refused) ... ok
test_budget_and_stock_race (test_v87.Rules.test_budget_and_stock_race) ... ok
test_budget_tighter_than_stock (test_v87.Rules.test_budget_tighter_than_stock) ... ok
test_draft_rule_cannot_be_used (test_v87.Rules.test_draft_rule_cannot_be_used) ... ok
test_draft_submit_pending_decisions_block_demo_approval (test_v87.Rules.test_draft_submit_pending_decisions_block_demo_approval) ... ok
test_editing_approved_makes_new_draft_and_keeps_history (test_v87.Rules.test_editing_approved_makes_new_draft_and_keeps_history) ... ok
test_invalid_rules (test_v87.Rules.test_invalid_rules) ... ok
test_two_admins_editing_rule (test_v87.Rules.test_two_admins_editing_rule) ... ok
test_detects_every_risk (test_v87.ShopifyPlan.test_detects_every_risk) ... /home/user/v86/server/test_v87.py:504: ResourceWarning: unclosed file <_io.TextIOWrapper name='/home/user/v86/server/web/data/seo.json' mode='r' encoding='utf-8'>
  seo = json.load(open(os.path.join(here, "web", "data", "seo.json"), encoding="utf-8"))
ResourceWarning: Enable tracemalloc to get the object allocation traceback
ok
test_missing_product_is_never_created (test_v87.ShopifyPlan.test_missing_product_is_never_created) ... ok
test_never_changes_sku_variant_or_fulfillment (test_v87.ShopifyPlan.test_never_changes_sku_variant_or_fulfillment) ... ok
test_title_diff_and_preview_has_no_productset (test_v87.ShopifyPlan.test_title_diff_and_preview_has_no_productset) ... ok
test_bad_inputs (test_profit.Properties.test_bad_inputs) ... ok
test_cost_scenarios (test_profit.Properties.test_cost_scenarios) ... ok
test_every_cost_line_lowers_contribution (test_profit.Properties.test_every_cost_line_lowers_contribution) ... ok
test_fee_once_per_order_not_per_line (test_profit.Properties.test_fee_once_per_order_not_per_line) ... ok
test_min_basket_is_minimal (test_profit.Properties.test_min_basket_is_minimal) ... ok
test_scenario_book_runs (test_profit.Properties.test_scenario_book_runs) ... ok
test_sets_are_not_split_into_components (test_profit.Properties.test_sets_are_not_split_into_components) ... ok
test_tax_is_never_revenue (test_profit.Properties.test_tax_is_never_revenue) ... ok
test_edge_cases (test_profit.Vectors.test_edge_cases) ... ok
test_monthly (test_profit.Vectors.test_monthly) ... ok
test_normal_cases (test_profit.Vectors.test_normal_cases) ... ok

----------------------------------------------------------------------
Ran 63 tests in 0.854s

OK
```
