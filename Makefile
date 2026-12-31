.PHONY: test-verify-ui test-legacy-anchor-compatibility test-bounded-execution test-corrected-content eval verify-fixtures validate-contracts test-contract-schema-validation test-parser-edge-cases check-guide-artifacts check-version-sync test-fetch-safety test-hosted-anchors test-hosted-api test-fetch-replay test-cli-contract test-scanner test release-archive conformance-kit

VERSION := $(shell python3 -c "import sys; sys.path.insert(0, 'scripts'); from guidecheck_constants import GUIDECHECK_VERSION; print(GUIDECHECK_VERSION)")

.PHONY: test-package-consumer test-posix-cli-contract
test-package-consumer:
	python3 scripts/test_package_consumer.py

eval:
	python3 scripts/eval_guidecheck.py
	python3 scripts/eval_profile_2_0_0.py
	python3 scripts/check_accepted_guides.py

.PHONY: test-fuzz
test-fuzz:
	python3 scripts/test_fuzz_robustness.py

verify-fixtures:
	python3 scripts/check_reference_verifier.py

validate-contracts:
	python3 scripts/validate_contracts.py

test-contract-schema-validation:
	python3 scripts/test_contract_schema_validation.py

test-parser-edge-cases:
	python3 scripts/test_parser_edge_cases.py

check-guide-artifacts:
	python3 scripts/check_guide_artifacts.py

check-version-sync:
	python3 scripts/check_version_sync.py

test-fetch-safety:
	python3 scripts/test_fetch_safety.py

test-hosted-anchors:
	python3 scripts/test_hosted_anchors.py

test-hosted-api:
	python3 scripts/test_hosted_api.py
	python3 scripts/test_transparency_log_safety.py
	python3 scripts/test_hosted_level4_containment.py
	python3 scripts/test_hosted_request_containment.py

test-fetch-replay:
	python3 scripts/test_fetch_replay.py

.PHONY: test-fetch-worker
test-fetch-worker:
	python3 scripts/test_fetch_worker.py

.PHONY: test-fetch-loopback
test-fetch-loopback:
	python3 scripts/test_fetch_loopback.py

test-cli-contract:
	python3 scripts/test_gate.py
	python3 scripts/test_cli_contract.py
	python3 scripts/test_caller_notes.py
	python3 scripts/test_readme_trial.py
	python3 scripts/test_self_guide.py
	python3 scripts/test_first_guide.py

test-posix-cli-contract:
	python3 scripts/test_posix_cli_contract.py

test-scanner:
	python3 scripts/test_scanner.py
	python3 scripts/test_scanner_hardening.py
	python3 scripts/test_scanner_channels.py
	python3 scripts/test_scanner_complexity.py

.PHONY: test-release-gate
test-release-gate:
	python3 scripts/test_release_ref_gate.py

test-bounded-execution:
	python3 scripts/test_bounded_execution.py

test-corrected-content:
	python3 scripts/test_corrected_content.py
	python3 scripts/test_corrected_audit_regressions.py

.PHONY: test-restricted-argv
test-restricted-argv:
	python3 scripts/test_restricted_argv.py
	python3 scripts/test_profile_3_0_0_schemas.py
	python3 scripts/test_restricted_fixtures.py
	python3 scripts/test_restricted_cli.py

test-legacy-anchor-compatibility:
	python3 scripts/test_legacy_anchor_compatibility.py
	python3 scripts/test_dispatch_compatibility.py
	python3 scripts/test_strict_compatibility.py
	python3 scripts/test_profile_dispatch.py

# Keep the established Python-only test entry point usable without Node.
test-verify-ui:
	node scripts/test_verify_ui.mjs

test: test-legacy-anchor-compatibility test-bounded-execution test-corrected-content test-restricted-argv eval verify-fixtures validate-contracts test-contract-schema-validation test-parser-edge-cases check-guide-artifacts check-version-sync test-fetch-safety test-hosted-anchors test-hosted-api test-fetch-replay test-fetch-worker test-fetch-loopback test-cli-contract test-posix-cli-contract test-scanner test-fuzz test-release-gate

# Full source archive for a GitHub release, matching prior build/ layout.
release-archive:
	mkdir -p build
	git archive --format=tar.gz --prefix=guidecheck-$(VERSION)/ -o build/guidecheck-$(VERSION).tar.gz HEAD
	git archive --format=zip --prefix=guidecheck-$(VERSION)/ -o build/guidecheck-$(VERSION).zip HEAD
	cd build && shasum -a 256 guidecheck-$(VERSION).tar.gz guidecheck-$(VERSION).zip > guidecheck-$(VERSION).SHA256SUMS
	cat build/guidecheck-$(VERSION).SHA256SUMS

# Standalone conformance kit: the fixture corpus and schemas an independent
# verifier implementation targets, pinned to one profile version.
conformance-kit:
	mkdir -p build
	git archive --format=tar.gz --prefix=guidecheck-conformance-kit-$(VERSION)/ \
		-o build/guidecheck-conformance-kit-$(VERSION).tar.gz HEAD \
		fixtures schemas profiles finding-ids.md verifier-conformance.md CHANGELOG.md
	cd build && shasum -a 256 guidecheck-conformance-kit-$(VERSION).tar.gz > guidecheck-conformance-kit-$(VERSION).SHA256SUMS
	cat build/guidecheck-conformance-kit-$(VERSION).SHA256SUMS
