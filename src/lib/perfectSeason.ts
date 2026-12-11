import { TEAMS } from "@/lib/season";

export type Era = "current" | "all-time";
export type Format = "core" | "full";
export type Position = "QB" | "RB" | "WR" | "TE" | "T" | "G" | "C" | "EDGE" | "DT" | "LB" | "CB" | "S" | "DEF" | "HC";
type SlotPosition = Position | "DP";
type Unit = "Offense" | "Defense" | "Coaching";
type Slot = { id: string; position: SlotPosition; unit: Unit; weight: number };

export const teams: Readonly<Record<string, string>> = Object.fromEntries(TEAMS.map(({ abbreviation, name }) => [abbreviation, name]));
const defensePositions: Position[] = ["EDGE", "DT", "LB", "CB", "S"];
export const positionLabels: Record<SlotPosition, string> = {
  QB: "Quarterback", RB: "Running back", WR: "Wide receiver", TE: "Tight end",
  T: "Offensive tackle", G: "Offensive guard", C: "Center", EDGE: "Edge rusher",
  DT: "Defensive tackle", LB: "Linebacker", CB: "Cornerback", S: "Safety",
  DEF: "Team defense", DP: "Defensive player", HC: "Head coach",
};

function slots(position: SlotPosition, unit: Unit, weight: number, count = 1): Slot[] {
  return Array.from({ length: count }, (_, i) => ({
    id: count === 1 ? position : `${position}${i + 1}`,
    position, unit, weight,
  }));
}

export const formats: Record<Format, { label: string; slots: Slot[]; canReroll: boolean }> = {
  core: {
    label: "Core Seven",
    canReroll: false,
    slots: [
      ...slots("QB", "Offense", 38), ...slots("RB", "Offense", 15),
      ...slots("WR", "Offense", 28), ...slots("TE", "Offense", 19),
      ...slots("DEF", "Defense", 80), ...slots("DP", "Defense", 20), ...slots("HC", "Coaching", 1),
    ],
  },
  full: {
    label: "Full Team",
    canReroll: true,
    slots: [
      ...slots("QB", "Offense", 28), ...slots("RB", "Offense", 9),
      ...slots("WR", "Offense", 8, 3), ...slots("TE", "Offense", 7),
      ...slots("T", "Offense", 7, 2), ...slots("G", "Offense", 6, 2), ...slots("C", "Offense", 6),
      ...slots("EDGE", "Defense", 12, 2), ...slots("DT", "Defense", 8, 2),
      ...slots("LB", "Defense", 8, 2), ...slots("CB", "Defense", 10, 3), ...slots("S", "Defense", 7, 2),
      ...slots("HC", "Coaching", 1),
    ],
  },
};

export type Card = { id: string; name: string; team: string; position: Position; year: number; rating: number };
export type Catalog = {
  season: number;
  throughWeek: number;
  cards: Record<string, [id: string, name: string, position: Position, year: number, rating: number][]>;
  opponents: number[];
};
export type Picks = Record<string, Card>;
type Random = () => number;

export function cardsForTeam(catalog: Catalog, team: string): Card[] {
  return (catalog.cards[team] ?? []).map(([id, name, position, year, rating]) => ({
    id, name, team, position, year, rating,
  }));
}

export function canFill(slot: Slot, position: Position): boolean {
  return slot.position === position || (slot.position === "DP" && defensePositions.includes(position));
}

export function availableCards(catalog: Catalog, team: string, openSlots: Slot[], used: Set<string>) {
  return cardsForTeam(catalog, team).filter((card) =>
    !used.has(card.id) && openSlots.some((slot) => canFill(slot, card.position)),
  );
}

export function spinTeam(catalog: Catalog, format: Format, picks: Picks, exclude?: string, random: Random = Math.random) {
  if (exclude && !formats[format].canReroll) return null;
  const openSlots = formats[format].slots.filter((slot) => !picks[slot.id]);
  const used = new Set(Object.values(picks).map((card) => card.id));
  if (!openSlots.length) return null;
  const eligible = Object.keys(catalog.cards).filter((team) =>
    team !== exclude && catalog.cards[team].some(([id, , position]) =>
      !used.has(id) && openSlots.some((slot) => canFill(slot, position)),
    ),
  );
  return eligible[Math.floor(random() * eligible.length)] ?? null;
}

export function teamRating(format: Format, picks: Picks) {
  const lineup = formats[format].slots;
  if (lineup.some((slot) => !picks[slot.id])) return null;
  const unitRating = (unit: Unit) => {
    const group = lineup.filter((slot) => slot.unit === unit);
    return group.reduce((sum, slot) => sum + picks[slot.id].rating * slot.weight, 0)
      / group.reduce((sum, slot) => sum + slot.weight, 0);
  };
  const offense = unitRating("Offense");
  const defense = unitRating("Defense");
  const coach = unitRating("Coaching");
  return { offense, defense, coach, overall: offense * 0.52 + defense * 0.38 + coach * 0.10 };
}

// All-Time starts from each franchise's strongest historical seasons, a
// tougher baseline than the Current snapshots. Calibrate each schedule
// so a 97 OVR roster is favored to win all 17 games across random draws.
const opponentRatingAdjustment: Record<Era, number> = { current: 1, "all-time": 11 };

export function simulateSeason(overall: number, opponents: readonly number[], era: Era, random: Random = Math.random) {
  const pool = opponents.map((rating) => rating - opponentRatingAdjustment[era]);
  return Array.from({ length: 17 }, (_, index) => {
    const [opponent] = pool.splice(Math.floor(random() * pool.length), 1);
    const chance = 1 / (1 + Math.exp((opponent - overall) / 4.5));
    return { week: index + 1, opponent, chance, won: random() < chance };
  });
}
