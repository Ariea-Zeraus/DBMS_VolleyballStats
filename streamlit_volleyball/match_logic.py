"""
match_logic.py - validation rules and SQL for creating, updating and deleting matches
in the REAL volleyball_db schema (MySQL 8). No Streamlit dependency, so it can be tested alone.
"""

# --- SQL used by the Manage-matches tab ---------------------------------------
SQL_NEXT_MATCH_ID = "SELECT COALESCE(MAX(match_id), 0) + 1 AS next_id FROM `Match`"
SQL_NEXT_SOURCE_ID = ("SELECT COALESCE(MAX(source_match_id), 0) + 1 AS next_id "
                      "FROM `Match` WHERE season_id = :season_id")

SQL_INSERT_MATCH = """
INSERT INTO `Match` (match_id, season_id, source_match_id, home_team_id, away_team_id,
                     match_date, competition_stage, home_sets_won, away_sets_won)
VALUES (:match_id, :season_id, :source_match_id, :home, :away,
        :match_date, :stage, :hw, :aw)
"""
SQL_INSERT_SET = """
INSERT INTO Match_Set (match_id, set_number, home_points, away_points)
VALUES (:match_id, :set_number, :hp, :ap)
"""
SQL_UPDATE_MATCH = """
UPDATE `Match` SET match_date = :match_date, competition_stage = :stage,
                   home_sets_won = :hw, away_sets_won = :aw
 WHERE match_id = :match_id
"""
SQL_UPDATE_SET = """
UPDATE Match_Set SET home_points = :hp, away_points = :ap
 WHERE match_id = :match_id AND set_number = :set_number
"""
# Children first, then the parent: the schema has no ON DELETE CASCADE.
SQL_DELETE_STATS = "DELETE FROM Player_Match_Stats WHERE match_id = :match_id"
SQL_DELETE_SETS = "DELETE FROM Match_Set WHERE match_id = :match_id"
SQL_DELETE_MATCH = "DELETE FROM `Match` WHERE match_id = :match_id"


def summarize_sets(sets):
    """
    sets: list of (home_points, away_points) in set order.
    Returns (home_sets_won, away_sets_won, errors); an empty error list means the
    result is valid for a best-of-five match (winner has 3 sets, loser 0-2).
    """
    errors = []
    if not 3 <= len(sets) <= 5:
        errors.append("A match has between 3 and 5 sets.")
        return 0, 0, errors
    hw = aw = 0
    for n, (hp, ap) in enumerate(sets, start=1):
        if hw == 3 or aw == 3:
            errors.append(f"Set {n} was played after the match was already decided.")
            break
        if hp < 0 or ap < 0:
            errors.append(f"Set {n}: points cannot be negative.")
            continue
        if hp == ap:
            errors.append(f"Set {n}: a set cannot end in a tie ({hp}-{ap}).")
            continue
        target = 15 if n == 5 else 25
        winner, loser = max(hp, ap), min(hp, ap)
        if winner < target or winner - loser < 2 or (winner > target and winner - loser != 2):
            errors.append(
                f"Set {n}: invalid score ({hp}-{ap}); must reach {target} with a 2-point lead "
                f"(and win by exactly 2 if above {target})."
            )
        if hp > ap:
            hw += 1
        else:
            aw += 1
    if not errors and max(hw, aw) != 3:
        errors.append("The match is not finished: one team must win exactly 3 sets.")
    return hw, aw, errors
