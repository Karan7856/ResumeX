import unittest

from app.ranking import select_candidate_groups


class SelectCandidateGroupsTests(unittest.TestCase):
    def test_candidate_counts_from_zero_through_four(self):
        expected_group_sizes = {
            0: (0, 0),
            1: (1, 0),
            2: (2, 0),
            3: (2, 1),
            4: (2, 2),
        }

        for count, expected_sizes in expected_group_sizes.items():
            with self.subTest(candidate_count=count):
                candidates = [
                    {"name": f"candidate-{index}", "score": count - index}
                    for index in range(count)
                ]

                top_candidates, lowest_candidates = select_candidate_groups(candidates)

                self.assertEqual(
                    (len(top_candidates), len(lowest_candidates)),
                    expected_sizes,
                )
                self.assertTrue(
                    set(map(id, top_candidates)).isdisjoint(map(id, lowest_candidates))
                )
                self.assertEqual(top_candidates, candidates[:2])
                self.assertEqual(lowest_candidates, candidates[len(top_candidates):][-2:])


if __name__ == "__main__":
    unittest.main()
