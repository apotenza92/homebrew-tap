import hashlib
import io
import json
import os
import sys
import subprocess
import textwrap
import tarfile
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import homebrew_publication as publication
import resolve_reconciliation as reconciliation


class PublicationContractTests(unittest.TestCase):
    def setUp(self):
        self.registry = publication.load_registry()

    def test_registry_owns_exactly_ten_distinct_casks(self):
        products = self.registry["products"]
        self.assertEqual(6, len(products))
        self.assertNotIn("fraia", products)
        casks = [entry[key] for entry in products.values() for key in ("stable_cask", "beta_cask") if entry[key]]
        self.assertEqual(10, len(set(casks)))
        self.assertEqual(["arm64"], products["caul"]["architectures"])
        self.assertEqual(["stable"], publication.product_channels(products["simple-mac-fixes"]))

    def test_registry_rejects_stable_only_products_with_beta_fields(self):
        for mutate in (
            lambda entry: entry.update(stable_advances_beta=True),
            lambda entry: entry["tag_patterns"].update(beta="^v.*$"),
        ):
            data = json.loads((ROOT / "homebrew-products.json").read_text())
            mutate(data["products"]["simple-mac-fixes"])
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "registry.json"
                path.write_text(json.dumps(data))
                with self.assertRaises(publication.PublicationError):
                    publication.load_registry(path)

    def build_stable_only_bundle(self, tag="v0.0.4"):
        temporary = tempfile.TemporaryDirectory()
        root = Path(temporary.name)
        (root / "Casks").mkdir()
        entry = self.registry["products"]["simple-mac-fixes"]
        (root / "Casks" / "simple-mac-fixes.rb").write_text(
            f'cask "simple-mac-fixes" do\n  version "{tag[1:]}"\n'
            f'  url "https://github.com/{entry["repository"]}/releases/download/v#{{version}}/Simple-Mac-Fixes-v#{{version}}-macos-arm64.zip"\nend\n'
        )
        artifacts = []
        for arch in entry["architectures"]:
            name = f"Simple-Mac-Fixes-{tag}-macos-{arch}.zip"
            artifacts.append({"name": name, "url": f"https://github.com/{entry['repository']}/releases/download/{tag}/{name}",
                              "size": 1, "sha256": "b" * 64, "channel": "stable", "architecture": arch})
        manifest = {
            "schema_version": 1, "product": "simple-mac-fixes", "source_repository": entry["repository"],
            "release_tag": tag, "release_commit": "a" * 40, "channel": "stable", "casks": ["simple-mac-fixes.rb"],
            "artifacts": artifacts, "applications": entry["applications"], "bundle_identifiers": entry["bundle_identifiers"],
            "architectures": entry["architectures"], "minimum_macos": entry["minimum_macos"],
            "native_validation": {"workflow_run_id": 12, "workflow_run_attempt": 1, "jobs": ["arm64", "x64"]},
        }
        (root / "manifest.json").write_text(json.dumps(manifest, sort_keys=True))
        (root / "SHA256SUMS").write_text("".join(
            f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.relative_to(root)}\n"
            for path in [root / "manifest.json", root / "Casks" / "simple-mac-fixes.rb"]
        ))
        return temporary, root

    def test_stable_only_product_publishes_just_its_stable_cask(self):
        temporary, root = self.build_stable_only_bundle()
        self.addCleanup(temporary.cleanup)
        manifest, casks = publication.validate_manifest(root, "simple-mac-fixes", "v0.0.4", "a" * 40, self.registry)
        self.assertEqual(["simple-mac-fixes.rb"], casks)
        self.assertEqual({"stable": "Simple Mac Fixes.app"}, manifest["applications"])

    def test_stable_only_product_rejects_beta_tags(self):
        temporary, root = self.build_stable_only_bundle("v0.0.4-beta.1")
        self.addCleanup(temporary.cleanup)
        with self.assertRaisesRegex(publication.PublicationError, "no beta channel"):
            publication.validate_manifest(root, "simple-mac-fixes", "v0.0.4-beta.1", "a" * 40, self.registry)

    def test_reconciliation_skips_beta_for_stable_only_products(self):
        output = io.StringIO()
        with patch.object(reconciliation, "gh", side_effect=AssertionError("no lookup needed")), \
             patch.object(sys, "argv", ["resolve_reconciliation.py", "--product", "simple-mac-fixes", "--channel", "beta"]), \
             patch.dict(os.environ, {}, clear=True), redirect_stdout(output):
            reconciliation.main()
        self.assertEqual("no-beta-channel", json.loads(output.getvalue())["reason"])

    def test_registry_rejects_duplicate_cask_ownership(self):
        data = json.loads((ROOT / "homebrew-products.json").read_text())
        data["products"]["caul"]["stable_cask"] = "butter-paper.rb"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "registry.json"
            path.write_text(json.dumps(data))
            with self.assertRaisesRegex(publication.PublicationError, "ownership"):
                publication.load_registry(path)

    def test_semver_orders_prerelease_before_final_and_rejects_downgrade(self):
        self.assertLess(publication.parse_version("1.2.3-beta.9"), publication.parse_version("1.2.3"))
        self.assertGreater(publication.parse_version("1.2.4-beta.1"), publication.parse_version("1.2.3"))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source"
            casks = root / "current"
            (source / "Casks").mkdir(parents=True)
            casks.mkdir()
            (source / "Casks" / "caul.rb").write_text('cask "caul" do\n  version "1.0.0"\nend\n')
            (casks / "caul.rb").write_text('cask "caul" do\n  version "1.0.1"\nend\n')
            with self.assertRaisesRegex(publication.PublicationError, "downgrade"):
                publication.apply_casks(source, ["caul.rb"], casks)

    def test_safe_extract_rejects_traversal_symlink_and_duplicate(self):
        for kind in ("traversal", "symlink", "duplicate"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as directory:
                bundle = Path(directory) / "bundle.tar.gz"
                with tarfile.open(bundle, "w:gz") as archive:
                    if kind == "traversal":
                        info = tarfile.TarInfo("../escape")
                        info.size = 1
                        archive.addfile(info, io.BytesIO(b"x"))
                    elif kind == "symlink":
                        info = tarfile.TarInfo("Casks/link.rb")
                        info.type = tarfile.SYMTYPE
                        info.linkname = "../../escape"
                        archive.addfile(info)
                    else:
                        for _ in range(2):
                            info = tarfile.TarInfo("manifest.json")
                            info.size = 2
                            archive.addfile(info, io.BytesIO(b"{}"))
                with self.assertRaisesRegex(publication.PublicationError, "Unsafe"):
                    publication.safe_extract(bundle, Path(directory) / "out")

    def build_bundle(self, mutate=None):
        temporary = tempfile.TemporaryDirectory()
        root = Path(temporary.name)
        (root / "Casks").mkdir()
        entry = self.registry["products"]["butter-paper"]
        tag = "v1.2.3"
        for channel, filename in (("stable", entry["stable_cask"]), ("beta", entry["beta_cask"])):
            prefix = "Butter-Paper" if channel == "stable" else "Butter-Paper-Beta"
            livecheck = (
                f'  livecheck do\n    url "https://github.com/{entry["repository"]}/releases"\n'
                '    strategy :page_match\n  end\n'
                if channel == "beta" else ""
            )
            (root / "Casks" / filename).write_text(
                f'cask "x" do\n  version "1.2.3"\n  url "https://github.com/{entry["repository"]}/releases/download/v#{{version}}/{prefix}-macOS-arm64.zip"\n{livecheck}end\n'
            )
        manifest = {
            "schema_version": 1,
            "product": "butter-paper",
            "source_repository": entry["repository"],
            "release_tag": tag,
            "release_commit": "a" * 40,
            "channel": "stable",
            "casks": [entry["stable_cask"], entry["beta_cask"]],
            "artifacts": [],
            "applications": entry["applications"],
            "bundle_identifiers": entry["bundle_identifiers"],
            "architectures": entry["architectures"],
            "minimum_macos": entry["minimum_macos"],
            "native_validation": {"workflow_run_id": 12, "workflow_run_attempt": 1, "jobs": ["arm64", "x64"]},
        }
        for channel in ("stable", "beta"):
            prefix = "Butter-Paper" if channel == "stable" else "Butter-Paper-Beta"
            for arch in entry["architectures"]:
                name = f"{prefix}-macOS-{arch}.zip"
                manifest["artifacts"].append({"name": name, "url": f"https://github.com/{entry['repository']}/releases/download/{tag}/{name}", "size": 1, "sha256": "b" * 64, "channel": channel, "architecture": arch})
        if mutate:
            mutate(root, manifest)
        (root / "manifest.json").write_text(json.dumps(manifest, sort_keys=True))
        checksum_paths = [root / "manifest.json", *sorted((root / "Casks").glob("*.rb"))]
        (root / "SHA256SUMS").write_text("".join(
            f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.relative_to(root)}\n" for path in checksum_paths
        ))
        return temporary, root

    def test_manifest_accepts_exact_stable_bundle(self):
        temporary, root = self.build_bundle()
        self.addCleanup(temporary.cleanup)
        manifest, casks = publication.validate_manifest(root, "butter-paper", "v1.2.3", "a" * 40, self.registry)
        self.assertEqual("stable", manifest["channel"])
        self.assertEqual(["butter-paper.rb", "butter-paper@beta.rb"], casks)

    def test_manifest_rejects_source_mismatch_extra_cask_and_bad_url(self):
        cases = {
            "source": lambda root, manifest: manifest.update(source_repository="evil/source"),
            "extra": lambda root, manifest: (root / "Casks" / "extra.rb").write_text("bad"),
            "url": lambda root, manifest: manifest["artifacts"][0].update(url="https://example.com/evil.zip"),
        }
        for name, mutation in cases.items():
            with self.subTest(name=name):
                temporary, root = self.build_bundle(mutation)
                self.addCleanup(temporary.cleanup)
                with self.assertRaises(publication.PublicationError):
                    publication.validate_manifest(root, "butter-paper", "v1.2.3", "a" * 40, self.registry)

    def test_checksum_rejects_missing_extra_and_modified_files(self):
        for name, mutation in {
            "missing": lambda root: (root / "SHA256SUMS").write_text(""),
            "extra": lambda root: (root / "extra").write_text("x"),
            "modified": lambda root: (root / "manifest.json").write_text("{}"),
        }.items():
            with self.subTest(name=name):
                temporary, root = self.build_bundle()
                self.addCleanup(temporary.cleanup)
                mutation(root)
                with self.assertRaises(publication.PublicationError):
                    publication.validate_manifest(root, "butter-paper", "v1.2.3", "a" * 40, self.registry)

    def test_apply_is_idempotent_and_changes_only_allowlisted_casks(self):
        temporary, root = self.build_bundle()
        self.addCleanup(temporary.cleanup)
        current = root / "current"
        current.mkdir()
        for path in (root / "Casks").glob("*.rb"):
            (current / path.name).write_bytes(path.read_bytes())
        (current / "unrelated.rb").write_text("untouched")
        self.assertEqual([], publication.apply_casks(root, ["butter-paper.rb", "butter-paper@beta.rb"], current))
        self.assertEqual("untouched", (current / "unrelated.rb").read_text())

    def test_failed_source_run_is_recoverable_only_after_public_verification(self):
        repository = "apotenza92/butter-paper"
        run = {"id": 42, "status": "completed", "conclusion": "failure"}

        def check(jobs):
            with patch.object(
                publication,
                "gh_json",
                return_value={"jobs": jobs},
            ):
                return publication.source_run_is_publishable(repository, run)

        self.assertTrue(check([
            {"name": "Verify public release and feeds", "conclusion": "success"},
            {"name": "Homebrew stable (arm64)", "conclusion": "failure"},
        ]))
        self.assertFalse(check([
            {"name": "Verify public release and feeds", "conclusion": "failure"},
            {"name": "Homebrew stable (arm64)", "conclusion": "failure"},
        ]))
        self.assertFalse(check([
            {"name": "Verify public release and feeds", "conclusion": "success"},
            {"name": "Publish stable release and eligible feeds", "conclusion": "failure"},
        ]))
        self.assertFalse(check([
            {"name": "Verify public release and feeds", "conclusion": "success"},
            {"name": "Homebrew stable (arm64)", "conclusion": "cancelled"},
        ]))

    def test_messenger_recovery_requires_reproduced_bundle_and_native_validation(self):
        run = dict(id=50967492692, run_attempt=1, status="completed", conclusion="failure")
        digest = "b6ee5b66189894d3a01dea3a663d02b2e42aa8a4782778905a541ec4f696de86"
        native = dict(name="Generate and validate Homebrew beta cask", conclusion="success")
        failed = dict(name="Verify exact pre-published attested bundle", conclusion="failure")
        jobs = [dict(name="Create Release", conclusion="success"),
                dict(name="Prepare Homebrew publication (Beta)", conclusion="failure",
                     steps=[native, failed])]
        with patch.object(publication, "gh_json", return_value={"jobs": jobs}):
            def allowed(bundle=digest):
                return publication.source_run_is_publishable(
                    "apotenza92/facebook-messenger-desktop", run, bundle)
            self.assertTrue(allowed())
            self.assertFalse(allowed("0" * 64))
            native["conclusion"] = "skipped"
            self.assertFalse(allowed())
            native["conclusion"] = "success"
            jobs[0]["conclusion"] = "failure"
            self.assertFalse(allowed())

    def test_dockmint_recovers_only_from_post_release_homebrew_failures(self):
        run = {"id": 42, "status": "completed", "conclusion": "failure"}
        required = [
            {"name": name, "conclusion": "success"}
            for name in (
                "stage-draft-release",
                "generate-signed-appcasts",
                "publish-release",
                "prepare-sparkle-publication",
            )
        ]
        gates = [
            {"name": f"sparkle-update-gate ({index})", "conclusion": "success"}
            for index in range(4)
        ]

        def check(jobs):
            with patch.object(publication, "gh_json", return_value={"jobs": jobs}):
                return publication.source_run_is_publishable(
                    "apotenza92/dockmint", run
                )

        self.assertTrue(check(required + gates + [
            {"name": "prepare-homebrew-publication", "conclusion": "failure"}
        ]))
        self.assertTrue(check(required + gates + [
            {"name": "validate-homebrew-casks (macos-15, arm64)", "conclusion": "failure"}
        ]))
        self.assertFalse(check(required + gates + [
            {"name": "publish-release", "conclusion": "failure"}
        ]))
        self.assertFalse(check(required + gates[:3] + [
            {"name": "prepare-homebrew-publication", "conclusion": "failure"}
        ]))

    def test_public_artifact_download_retries_transient_tls_errors(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "artifact.dmg"
            with (
                patch.object(
                    publication.urllib.request,
                    "urlretrieve",
                    side_effect=[urllib.error.URLError("temporary TLS failure"), None],
                ) as retrieve,
                patch.object(publication.time, "sleep") as sleep,
            ):
                publication.download_public_artifact(
                    "https://example.test/artifact.dmg",
                    destination,
                )
        self.assertEqual(2, retrieve.call_count)
        sleep.assert_called_once_with(5)

    def test_public_artifact_download_keeps_tls_verification_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "artifact.dmg"
            with (
                patch.object(
                    publication.urllib.request,
                    "urlretrieve",
                    side_effect=urllib.error.URLError("persistent TLS failure"),
                ) as retrieve,
                patch.object(publication.time, "sleep") as sleep,
            ):
                with self.assertRaisesRegex(
                    publication.PublicationError,
                    "failed after 4 attempts",
                ):
                    publication.download_public_artifact(
                        "https://example.test/artifact.dmg",
                        destination,
                    )
        self.assertEqual(4, retrieve.call_count)
        self.assertEqual(3, sleep.call_count)

    def test_dispatch_workflow_serialises_each_product_and_uses_scoped_repository_token(self):
        workflow = (ROOT / ".github/workflows/publish-homebrew.yml").read_text()
        self.assertIn("group: homebrew-tap-publication-${{ inputs.product || github.event.client_payload.product }}", workflow)
        self.assertNotIn("environment: tap-publication", workflow)
        self.assertNotIn("HOMEBREW_PUBLISHER_PRIVATE_KEY", workflow)
        self.assertNotIn("actions/create-github-app-token", workflow)
        self.assertIn("permissions:\n  contents: write", workflow)
        self.assertIn("token: ${{ github.token }}", workflow)
        self.assertNotIn("pull_request:", workflow)

    def test_daily_reconciliation_covers_all_products_and_is_fail_open_per_item(self):
        workflow = (ROOT / ".github/workflows/reconcile-homebrew.yml").read_text()
        self.assertIn('cron: "19 3 * * 1-6"', workflow)
        self.assertIn('cron: "19 3 * * 0"', workflow)
        self.assertIn("github.event_name == 'schedule' && github.event.schedule == '19 3 * * 1-6'", workflow)
        self.assertIn("fail-fast: false", workflow)
        self.assertIn("max-parallel: 1", workflow)
        for product in self.registry["products"]:
            self.assertIn(product, workflow)

    def test_stale_or_unavailable_main_routes_to_native_publication(self):
        workflow = (ROOT / ".github/workflows/reconcile-product.yml").read_text()
        self.assertIn("ref: ${{ inputs.verify_noop && 'main' || '' }}", workflow)
        self.assertIn("steps.release.outputs.eligible == 'true' && steps.fresh.outputs.current != 'true'", workflow)
        self.assertIn("if: needs.resolve.outputs.eligible == 'true'", workflow)
        self.assertIn("if: inputs.verify_noop && steps.release.outputs.eligible == 'true'", workflow)
        fresh = workflow.split("        id: fresh\n", 1)[1].split("\n      - ", 1)[0]
        self.assertIn("if: steps.proof.outputs.changed == 'false'", fresh)
        script = textwrap.dedent(fresh.split("        run: |\n", 1)[1])
        stub = r"""
        git() {
          case "$*" in
            'rev-parse HEAD') echo "$LOCAL_SHA" ;;
            'ls-remote --exit-code origin refs/heads/main')
              [[ -n "$REMOTE_SHA" ]] || return 2
              printf '%s\trefs/heads/main\n' "$REMOTE_SHA" ;;
            *) exit 3 ;;
          esac
        }
        """
        for remote, expected in [("a" * 40, "current=true"), ("b" * 40, ""), ("", "")]:
            with self.subTest(remote=remote), tempfile.TemporaryDirectory() as temp:
                output = Path(temp) / "output"
                output.touch()
                env = dict(os.environ, LOCAL_SHA="a" * 40, REMOTE_SHA=remote,
                           GITHUB_OUTPUT=str(output), GITHUB_STEP_SUMMARY=str(Path(temp) / "summary"))
                subprocess.run(["bash", "-c", stub + script], env=env, check=True)
                self.assertEqual(expected, output.read_text().strip())

    def test_exact_noop_proof_detects_same_version_drift_without_modifying_checkout(self):
        temporary, root = self.build_stable_only_bundle()
        self.addCleanup(temporary.cleanup)
        archive = root / "test.tar.gz"
        with tarfile.open(archive, "w:gz") as bundle:
            for name in ("manifest.json", "Casks", "SHA256SUMS"):
                bundle.add(root / name, arcname=name)
        copy = root / "copy"
        copy.mkdir()
        source = root / "Casks" / "simple-mac-fixes.rb"
        original = source.read_bytes()
        (copy / source.name).write_bytes(original + b"# same-version drift\n")
        argv = ["homebrew_publication.py", "--product", "simple-mac-fixes",
                "--tag", "v0.0.4", "--commit", "a" * 40, "--run-id", "12",
                "--run-attempt", "1", "--correlation", "reconcile:test:12:1",
                "--bundle", str(archive), "--apply", "--casks-dir", str(copy)]
        output = root / "github-output"
        with patch.object(sys, "argv", argv), patch.dict(os.environ, {"GITHUB_OUTPUT": str(output)}), \
             patch.object(publication, "verify_attestation") as attest, \
             patch.object(publication, "verify_public_state") as verify, redirect_stdout(io.StringIO()):
            publication.main()
            self.assertIn("changed=true", output.read_text().splitlines())
            output.unlink()
            publication.main()
            self.assertIn("changed=false", output.read_text().splitlines())
            self.assertEqual(2, attest.call_count)
            self.assertEqual(2, verify.call_count)
            output.unlink()
            verify.side_effect = publication.PublicationError("digest mismatch")
            with self.assertRaises(publication.PublicationError):
                publication.main()
            self.assertFalse(output.exists())
        self.assertEqual(original, source.read_bytes())

    def test_reconciliation_treats_failed_source_release_as_healthy_noop(self):
        commit = "a" * 40

        def fake_gh(endpoint):
            if endpoint.endswith("/releases?per_page=100"):
                return [{
                    "draft": False,
                    "prerelease": False,
                    "tag_name": "v1.4.2",
                    "assets": [{"name": publication.BUNDLE_NAME}],
                }]
            if "/git/ref/tags/" in endpoint:
                return {"object": {"type": "commit", "sha": commit}}
            if "/actions/workflows/" in endpoint:
                return {"workflow_runs": []}
            self.fail(f"Unexpected endpoint: {endpoint}")

        output = io.StringIO()
        with patch.object(reconciliation, "gh", side_effect=fake_gh), \
             patch.object(sys, "argv", ["resolve_reconciliation.py", "--product",
                                        "facebook-messenger-desktop", "--channel", "stable"]), \
             patch.dict(os.environ, {}, clear=True), redirect_stdout(output):
            reconciliation.main()

        self.assertEqual({
            "eligible": False,
            "product": "facebook-messenger-desktop",
            "channel": "stable",
            "tag": "v1.4.2",
            "reason": "no-successful-source-run",
        }, json.loads(output.getvalue()))

    def test_legacy_direct_cask_writers_are_retired(self):
        for path in (
            ROOT / ".github/workflows/update-fraia-casks.yml",
            ROOT / ".github/workflows/update-messenger-casks.yml",
            ROOT / "scripts/update-fraia-casks.sh",
            ROOT / "scripts/update-messenger-casks.sh",
        ):
            self.assertFalse(path.exists(), path)

    def test_only_beta_casks_may_point_at_github_prereleases(self):
        # Beta casks track GitHub pre-releases by design; brew audit rejects
        # those unless that one check is skipped, and stable casks keep it.
        script = (ROOT / "scripts/publish-homebrew.sh").read_text()
        audits = [line for line in script.splitlines() if "audit_with_retry.py" in line]
        stable = [line for line in audits if "STABLE_CASK" in line]
        beta = [line for line in audits if "BETA_CASK" in line]
        self.assertEqual(len(stable), 1, audits)
        self.assertEqual(len(beta), 1, audits)
        self.assertNotIn("--except", stable[0])
        self.assertIn("--except=github_prerelease_version", beta[0])
        self.assertEqual(len(audits), 2, audits)


if __name__ == "__main__":
    unittest.main()
