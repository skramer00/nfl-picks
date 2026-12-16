import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { availableCards, canFill, cardsForTeam, formats, simulateSeason, spinTeam, teamRating, teams, withCareerPeaks, type Catalog, type Era, type Format, type Picks } from "./perfectSeason";

function pool(era: Era): Catalog {
  return JSON.parse(readFileSync(new URL(`../../public/perfect-season/${era}.json`, import.meta.url), "utf8"));
}

test("both era catalogs cover all franchises with legal ratings and enough choices for both drafts", () => {
  for (const era of ["current", "all-time"] as const) {
    const catalog = pool(era);
    assert.deepEqual(Object.keys(catalog.cards).sort(), Object.keys(teams).sort());
    assert.equal(catalog.opponents.length, 32);
    for (const team of Object.keys(teams)) {
      assert.ok(catalog.cards[team].every(([, , , , rating]) => Number.isInteger(rating) && rating >= 60 && rating <= 99));
    }
    for (const format of ["core", "full"] as const) {
      const lineup = formats[format].slots;
      assert.equal(lineup.length, format === "core" ? 7 : 23);
      const picks: Picks = {};
      // Repeatedly select the same franchise when possible and check format-specific rerolls.
      for (let index = 0; index < lineup.length; index++) {
        const team = spinTeam(catalog, format, picks, undefined, () => 0);
        assert.ok(team);
        const reroll = spinTeam(catalog, format, picks, team, () => 0);
        if (format === "full") assert.ok(reroll && reroll !== team);
        else assert.equal(reroll, null);
        const options = lineup.filter((slot) => !picks[slot.id]);
        const used = new Set(Object.values(picks).map((card) => card.id));
        const [card] = availableCards(catalog, team, options, used);
        const slot = options.find((open) => canFill(open, card.position));
        assert.ok(slot);
        assert.ok(!used.has(card.id));
        picks[slot.id] = card;
      }
      assert.equal(spinTeam(catalog, format, picks), null);
      assert.ok(teamRating(format, picks));
    }
  }
});

test("players who changed teams retain one identity and a franchise-specific entry", () => {
  const catalog = pool("all-time");
  const find = (name: string, team: string) => catalog.cards[team].find(([, player]) => player === name);
  const sanFrancisco = find("Jerry Rice", "SF");
  const raiders = find("Jerry Rice", "LV");
  assert.ok(sanFrancisco && raiders);
  assert.equal(sanFrancisco[0], raiders[0]);
  assert.ok(sanFrancisco[4] > raiders[4]);
});

test("All-Time players use their career peak with every eligible franchise", () => {
  const rawCatalog = pool("all-time");
  const catalog = withCareerPeaks(rawCatalog);
  const [rb] = formats.core.slots.filter((slot) => slot.position === "RB");
  const jets = availableCards(catalog, "NYJ", [rb], new Set());
  const lt = jets.find((card) => card.name === "LaDainian Tomlinson");
  assert.ok(lt);
  assert.equal(lt.rating, 99);
  assert.equal(lt.year, 2006);
  assert.equal(lt.team, "NYJ");
  assert.equal(lt.peakTeam, "LAC");
  assert.equal(jets[0], lt);

  const chargers = availableCards(catalog, "LAC", [rb], new Set([lt.id]));
  assert.ok(!chargers.some((card) => card.id === lt.id));

  const atlanta = cardsForTeam(catalog, "ATL");
  const gonzalez = atlanta.find((card) => card.name === "Tony Gonzalez");
  assert.ok(gonzalez);
  assert.equal(gonzalez.rating, 99);
  assert.equal(gonzalez.peakTeam, "KC");

  for (const [team, franchiseCards] of Object.entries(rawCatalog.cards)) {
    const sourceCards = new Map(franchiseCards.map((card) => [`${card[0]}:${card[3]}`, card]));
    for (const card of catalog.cards[team]) {
      if (card[2] === "HC" || card[2] === "DEF") {
        assert.deepEqual(card, sourceCards.get(`${card[0]}:${card[3]}`));
      }
    }
  }
});

test("the season draws 17 distinct opponents without changing the pool and favors a stronger roster", () => {
  const opponents = Array.from({ length: 32 }, (_, index) => 65 + index);
  const stronger = simulateSeason(99, opponents, "current", () => 0.6);
  const weaker = simulateSeason(60, opponents, "current", () => 0.6);
  assert.equal(stronger.length, 17);
  assert.equal(new Set(stronger.map((game) => game.opponent)).size, 17);
  assert.equal(opponents.length, 32);
  assert.deepEqual(stronger.map((game) => game.opponent), weaker.map((game) => game.opponent));
  assert.ok(stronger.every((game, i) => game.chance > weaker[i].chance));
});

test("97 OVR is favored to go undefeated across random schedules in either era", () => {
  for (const era of ["current", "all-time"] as const) {
    const { opponents } = pool(era);
    let state = 1;
    const random = () => {
      state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
      return state / 2 ** 32;
    };
    const perfectSeasonChance = (overall: number) => {
      let total = 0;
      const schedules = 1000;
      for (let i = 0; i < schedules; i++) {
        const games = simulateSeason(overall, opponents, era, random);
        total += games.reduce((chance, game) => chance * game.chance, 1);
      }
      return total / schedules;
    };
    const elite = perfectSeasonChance(97);
    assert.ok(elite > 0.50 && elite < 0.70, `${era}: ${elite}`);
    assert.ok(perfectSeasonChance(92) < 0.25);
    assert.ok(perfectSeasonChance(99) > elite);
  }
});

test("team grade uses the assigned roster slots and boosts a stronger defense", () => {
  for (const format of ["core", "full"] as Format[]) {
    const picks: Picks = {};
    for (const slot of formats[format].slots) {
      picks[slot.id] = { id: slot.id, name: slot.id, team: "LAC", position: "QB", year: 2026, rating: 83 };
    }
    assert.equal(teamRating(format, picks)?.overall, 83);
    const defensiveSlot = formats[format].slots.find((slot) => slot.unit === "Defense")!;
    picks[defensiveSlot.id].rating = 95;
    assert.ok(teamRating(format, picks)!.overall > 83);
  }
});

test("historical benchmarks cover each roster position and the top tight ends stay distinct by franchise", () => {
  const catalog = pool("all-time");
  const benchmarks = JSON.parse(readFileSync(
    new URL("../../scripts/perfect-season-rating-benchmarks.json", import.meta.url), "utf8",
  )) as {
    playerPeaks: [string, string, number, string, number][];
    coachPeaks: [string, string, number, number][];
    defensePeaks: [string, number, number][];
  };
  for (const [name, team, season, position, grade] of benchmarks.playerPeaks) {
    assert.ok(catalog.cards[team].some(([, n, p, y, r]) => n === name && p === position && y === season && r === grade),
      `${name} ${team} ${season}`);
  }
  for (const [name, team, season, grade] of benchmarks.coachPeaks) {
    assert.ok(catalog.cards[team].some(([, n, p, y, r]) => n === name && p === "HC" && y === season && r === grade));
  }
  for (const [team, season, grade] of benchmarks.defensePeaks) {
    assert.ok(catalog.cards[team].some(([, , p, y, r]) => p === "DEF" && y === season && r >= grade));
  }
  const chiefs = catalog.cards.KC.find(([, name]) => name === "Tony Gonzalez");
  const falcons = catalog.cards.ATL.find(([, name]) => name === "Tony Gonzalez");
  assert.ok(chiefs && falcons);
  assert.equal(chiefs[0], falcons[0]);
  assert.equal(chiefs[4], 99);
  assert.equal(falcons[4], 96);
  const topTightEnds = Object.values(catalog.cards).flat().filter(([, , position, , grade]) =>
    position === "TE" && grade >= chiefs[4],
  );
  assert.ok(new Set(topTightEnds.map(([id]) => id)).size <= 3);
});

test("recent All-Pro blockers outperform inexperienced blockers on the current scale", () => {
  const catalog = pool("current");
  const grade = (team: string, player: string) => {
    const card = catalog.cards[team].find(([, name]) => name === player);
    assert.ok(card, player);
    return card[4];
  };
  assert.ok(grade("DET", "Penei Sewell") > grade("CLE", "Spencer Fano"));
  assert.ok(grade("KC", "Creed Humphrey") > grade("TB", "Graham Barton"));
});
