-- UAE football data model
-- Grain of every table is documented on its first line.

DROP TABLE IF EXISTS player_match_stats;
DROP TABLE IF EXISTS player_match_stats_long;
DROP TABLE IF EXISTS matches;
DROP TABLE IF EXISTS players;
DROP TABLE IF EXISTS teams;
DROP TABLE IF EXISTS competitions;

-- One row per club appearing in either source.
CREATE TABLE teams (
    team_id             INTEGER PRIMARY KEY,
    team_name           VARCHAR NOT NULL,       -- canonical name (stats.xlsx naming, where available)
    source_stats_team_id VARCHAR,                -- original id from stats.xlsx, NULL if roster-only club
    roster_team_name    VARCHAR                  -- original short name from Players.xlsx, NULL if stats-only
);

-- One row per competition/season. Single static row here: neither source
-- names the competition explicitly (ASSUMPTION: UAE Pro League, see README).
CREATE TABLE competitions (
    competition_id   INTEGER PRIMARY KEY,
    competition_name VARCHAR NOT NULL,
    season           VARCHAR NOT NULL
);

-- One row per distinct player identity after integrating the roster
-- (Players.xlsx) and match-event (stats.xlsx) sources. player_id is a
-- generated surrogate key -- NOT the same as either source's raw id, since
-- neither is a reliable, collision-free identifier on its own.
CREATE TABLE players (
    player_id              INTEGER PRIMARY KEY,
    player_name             VARCHAR NOT NULL,
    player_category         VARCHAR,             -- Local / Foreign / Resident (roster source only)
    weight                  DOUBLE,               -- kg, roster source only
    height                  DOUBLE,               -- cm, roster source only
    position                VARCHAR,              -- standardised: Goalkeeper/Defender/Midfielder/Attacker
    season                  VARCHAR,
    team_id                 INTEGER REFERENCES teams(team_id),
    source_stats_player_id  VARCHAR,              -- original id from stats.xlsx, if matched
    nationality              VARCHAR,              -- stats source only
    date_of_birth            DATE,                 -- stats source only
    match_score              DOUBLE                -- roster<->stats name-match confidence (0-100), NULL if unmatched/not applicable
);

-- One row per match. No home/away flag exists in the source data, so
-- team_a_id / team_b_id are an unordered pair, not home/away.
CREATE TABLE matches (
    match_id     VARCHAR PRIMARY KEY,
    match_date   DATE NOT NULL,
    team_a_id    INTEGER REFERENCES teams(team_id),
    team_b_id    INTEGER REFERENCES teams(team_id)
);

-- One row per (match, player, stat_type) -- the raw long/EAV form, kept for
-- completeness and auditability against the original stats.xlsx export.
CREATE TABLE player_match_stats_long (
    match_id        VARCHAR REFERENCES matches(match_id),
    player_id       INTEGER REFERENCES players(player_id),
    stats_player_id VARCHAR,
    stat_type       VARCHAR NOT NULL,
    stat_value      INTEGER NOT NULL
);

-- One row per (match, player) -- the analysis-friendly fact table, with the
-- most commonly-used stat types pivoted into named columns.
CREATE TABLE player_match_stats (
    match_id            VARCHAR REFERENCES matches(match_id),
    player_id           INTEGER REFERENCES players(player_id),
    minsPlayed           INTEGER,
    gameStarted           INTEGER,
    goals                 INTEGER,
    goalAssist            INTEGER,
    totalScoringAtt       INTEGER,
    ontargetScoringAtt    INTEGER,
    totalPass             INTEGER,
    accuratePass          INTEGER,
    totalTackle           INTEGER,
    wonTackle             INTEGER,
    totalClearance        INTEGER,
    totalThrows           INTEGER,
    fouls                 INTEGER,
    wasFouled             INTEGER,
    yellowCard            INTEGER,
    redCard               INTEGER,
    secondYellow          INTEGER,
    saves                 INTEGER,
    goalsConceded         INTEGER,
    cleanSheet            INTEGER,
    penaltySave           INTEGER,
    totalSubOn            INTEGER,
    totalSubOff           INTEGER,
    PRIMARY KEY (match_id, player_id)
);
