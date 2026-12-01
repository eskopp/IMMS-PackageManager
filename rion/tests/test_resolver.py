import unittest

from rion.errors import ResolutionError
from rion.resolver import Resolver


def pkg(name: str, version: str, **deps: str) -> dict:
    return {"name": name, "version": version, "dependencies": deps, "sha256": f"sha-{name}-{version}", "size": 1}


def names(plan) -> list[tuple[str, str]]:
    return [(item.name, item.version) for item in plan.items]


class ResolverTests(unittest.TestCase):
    def test_transitive_resolution_picks_highest_compatible(self) -> None:
        available = {"app": [pkg("app", "2.0.0", lib=">=2,<3")],
                     "lib": [pkg("lib", "1.5.0"), pkg("lib", "2.1.0"), pkg("lib", "2.0.0"), pkg("lib", "3.0.0")]}
        plan = Resolver(available).resolve(["app>=2"])
        self.assertEqual(names(plan), [("lib", "2.1.0"), ("app", "2.0.0")])
        self.assertEqual(plan.roots, {"app": "2.0.0"})

    def test_dependencies_come_before_dependents(self) -> None:
        available = {"a": [pkg("a", "1", b=">=1")], "b": [pkg("b", "1", c=">=1")], "c": [pkg("c", "1")]}
        self.assertEqual([n for n, _ in names(Resolver(available).resolve(["a"]))], ["c", "b", "a"])

    def test_exact_and_range_requirements(self) -> None:
        available = {"lib": [pkg("lib", "1.0"), pkg("lib", "1.4"), pkg("lib", "2.0")]}
        self.assertEqual(names(Resolver(available).resolve(["lib==1.0"])), [("lib", "1.0")])
        self.assertEqual(names(Resolver(available).resolve(["lib>=1,<2"])), [("lib", "1.4")])
        self.assertEqual(names(Resolver(available).resolve(["lib"])), [("lib", "2.0")])
        self.assertEqual(names(Resolver(available).resolve(["lib~=1.0"])), [("lib", "1.4")])

    def test_versions_are_compared_numerically(self) -> None:
        available = {"lib": [pkg("lib", "1.9.0"), pkg("lib", "1.10.0"), pkg("lib", "1.2.0")]}
        self.assertEqual(names(Resolver(available).resolve(["lib"])), [("lib", "1.10.0")])

    def test_prereleases_need_explicit_opt_in(self) -> None:
        available = {"lib": [pkg("lib", "1.0.0"), pkg("lib", "2.0.0rc1")]}
        self.assertEqual(names(Resolver(available).resolve(["lib"])), [("lib", "1.0.0")])
        self.assertEqual(names(Resolver(available).resolve(["lib>=2.0.0rc1"])), [("lib", "2.0.0rc1")])

    def test_cycles_are_accepted(self) -> None:
        available = {"a": [pkg("a", "1", b=">=1")], "b": [pkg("b", "1", a=">=1")]}
        plan = Resolver(available).resolve(["a"])
        self.assertEqual(sorted(names(plan)), [("a", "1"), ("b", "1")])
        self.assertEqual(plan.items[0].resolved, {"a": "1"} if plan.items[0].name == "b" else {"b": "1"})

    def test_self_consistent_diamond(self) -> None:
        available = {"top": [pkg("top", "1", left=">=1", right=">=1")],
                     "left": [pkg("left", "1", base=">=1,<3")], "right": [pkg("right", "1", base=">=2")],
                     "base": [pkg("base", "1"), pkg("base", "2"), pkg("base", "3")]}
        plan = Resolver(available).resolve(["top"])
        self.assertEqual(dict(names(plan))["base"], "2")  # 3 would violate left (<3)

    def test_conflict_inside_one_closure_fails(self) -> None:
        available = {"app": [pkg("app", "1", x=">=1,<2", y=">=1")],
                     "x": [pkg("x", "1.0")], "y": [pkg("y", "1", x=">=2")]}
        with self.assertRaises(ResolutionError) as context:
            Resolver(available).resolve(["app"])
        self.assertIn("x", str(context.exception))

    def test_unsatisfiable_and_missing_packages_fail(self) -> None:
        available = {"app": [pkg("app", "1", lib=">=5")], "lib": [pkg("lib", "1")]}
        with self.assertRaises(ResolutionError):
            Resolver(available).resolve(["app"])
        with self.assertRaises(ResolutionError):
            Resolver(available).resolve(["ghost"])

    def test_separate_requests_may_use_different_versions_of_a_library(self) -> None:
        available = {"analog": [pkg("analog", "1", lib=">=1,<2")], "digital": [pkg("digital", "1", lib=">=2")],
                     "lib": [pkg("lib", "1.1"), pkg("lib", "2.0")]}
        plan = Resolver(available).resolve(["analog", "digital"])
        self.assertEqual(sorted(names(plan)), [("analog", "1"), ("digital", "1"), ("lib", "1.1"), ("lib", "2.0")])

    def test_same_package_named_twice_is_combined(self) -> None:
        available = {"lib": [pkg("lib", "1"), pkg("lib", "2"), pkg("lib", "3")]}
        self.assertEqual(names(Resolver(available).resolve(["lib>=2", "lib<3"])), [("lib", "2")])
        with self.assertRaises(ResolutionError):
            Resolver(available).resolve(["lib>=3", "lib<2"])

    def test_shared_item_with_different_dependency_choice_is_ambiguous(self) -> None:
        available = {"p": [pkg("p", "1", shared=">=1", dep=">=1")], "q": [pkg("q", "1", shared=">=1", dep="<2")],
                     "shared": [pkg("shared", "1", dep=">=1")], "dep": [pkg("dep", "1"), pkg("dep", "2")]}
        with self.assertRaises(ResolutionError) as context:
            Resolver(available).resolve(["p", "q"])
        self.assertIn("different dependency versions", str(context.exception))

    def test_resolution_is_reproducible(self) -> None:
        available = {"a": [pkg("a", "1", b=">=1", c=">=1")], "b": [pkg("b", "1"), pkg("b", "2")], "c": [pkg("c", "1")]}
        first = Resolver(available).resolve(["a", "c"])
        second = Resolver(dict(reversed(list(available.items())))).resolve(["c", "a"])
        self.assertEqual(first, second)

    def test_invalid_requirements_are_rejected(self) -> None:
        for text in ("", "Bad Name", "lib[extra]", "lib; python_version<'3'", "lib @ http://x/y.whl", "lib>>1"):
            with self.assertRaises(ResolutionError, msg=text):
                Resolver({}).resolve([text])

    def test_callable_source_is_queried_lazily_and_cached(self) -> None:
        calls: list[str] = []

        def source(name: str) -> list[dict]:
            calls.append(name)
            return {"a": [pkg("a", "1", b=">=1")], "b": [pkg("b", "1")]}[name]

        Resolver(source).resolve(["a", "b"])
        self.assertEqual(sorted(calls), ["a", "b"])

    def test_checksum_and_size_are_carried_into_the_plan(self) -> None:
        plan = Resolver({"a": [pkg("a", "1")]}).resolve(["a"])
        self.assertEqual((plan.items[0].sha256, plan.items[0].size), ("sha-a-1", 1))
