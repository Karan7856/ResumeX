def rank_candidates(candidates):
    """Rank snapshot entries by score, then stable candidate identifier."""
    return sorted(
        candidates,
        key=lambda candidate: (
            -(candidate["score"] if candidate["score"] is not None else float("-inf")),
            candidate["candidate_id"],
        ),
    )


def select_candidate_groups(sorted_candidates, group_size=2):
    """Select descending top candidates and disjoint lowest candidates."""
    top_candidates = sorted_candidates[:group_size]
    remaining_candidates = sorted_candidates[len(top_candidates):]
    lowest_candidates = remaining_candidates[-group_size:]
    return top_candidates, lowest_candidates
