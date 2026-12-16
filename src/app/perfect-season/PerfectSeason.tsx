"use client";

import { useRef, useState } from "react";
import {
  availableCards, canFill, formats, positionLabels, simulateSeason, spinTeam, teamRating, teams, withCareerPeaks,
  type Card, type Catalog, type Era, type Format, type Picks,
} from "@/lib/perfectSeason";

const panel = "rounded-2xl border border-gray-700 bg-gray-950 p-5 sm:p-7";
const eras = {
  current: { label: "Current", description: "Draft from this season’s roster snapshot." },
  "all-time": { label: "All-Time", description: "Draft players at their career peak from any franchise they played for." },
};
const pageSize = 16;
const searchText = (value: string) => value.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();

function cardSeason(card: Card) {
  if (!card.peakTeam) return String(card.year);
  const franchise = teams[card.peakTeam].split(" ").at(-1);
  return `Peak: ${card.year} ${franchise}`;
}

export default function PerfectSeason() {
  const [era, setEra] = useState<Era>("current");
  const [format, setFormat] = useState<Format>("core");
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [team, setTeam] = useState<string | null>(null);
  const [rerolled, setRerolled] = useState(false);
  const [picks, setPicks] = useState<Picks>({});
  const [position, setPosition] = useState("");
  const [query, setQuery] = useState("");
  const [visible, setVisible] = useState(pageSize);
  const [candidate, setCandidate] = useState<Card | null>(null);
  const [results, setResults] = useState<ReturnType<typeof simulateSeason> | null>(null);
  const [announce, setAnnounce] = useState("");
  const simulateButton = useRef<HTMLButtonElement>(null);
  const searchField = useRef<HTMLInputElement>(null);
  const resultHeading = useRef<HTMLHeadingElement>(null);
  const lockButton = useRef<HTMLButtonElement>(null);
  const { slots: lineup, canReroll } = formats[format];
  const open = lineup.filter((slot) => !picks[slot.id]);
  const count = lineup.length - open.length;
  const ratings = teamRating(format, picks);
  const wins = results?.filter((game) => game.won).length ?? 0;
  const selectedSlot = open.find((slot) => slot.id === position);
  const target = candidate && (selectedSlot ?? open.find((slot) => canFill(slot, candidate.position)));
  const legal = catalog && team
    ? availableCards(catalog, team, selectedSlot ? [selectedSlot] : open, new Set(Object.values(picks).map((pick) => pick.id)))
    : [];
  const normalizedQuery = searchText(query.trim());
  const filtered = legal.filter((card) => searchText(`${card.name} ${card.year} ${card.position}`).includes(normalizedQuery));

  async function start() {
    setLoading(true);
    setError("");
    try {
      const response = await fetch(`/perfect-season/${era}.json?ratings=2`);
      if (!response.ok) throw new Error("Unable to load the roster catalog");
      const data: Catalog = await response.json();
      const draftCatalog = era === "all-time" ? withCareerPeaks(data) : data;
      const firstTeam = spinTeam(draftCatalog, format, {});
      if (!firstTeam) throw new Error("No eligible franchises");
      setCatalog(draftCatalog);
      setTeam(firstTeam);
      setVisible(pageSize);
      setAnnounce(`Draft started. ${teams[firstTeam]} selected for pick 1 of ${lineup.length}.`);
      requestAnimationFrame(() => searchField.current?.focus());
    } catch {
      setError("The roster could not load. Please try again.");
    } finally {
      setLoading(false);
    }
  }

  function rerollTeam() {
    if (!catalog || !canReroll || !team || rerolled) return;
    const next = spinTeam(catalog, format, picks, team);
    if (!next) return;
    setTeam(next);
    setRerolled(true);
    setCandidate(null);
    setPosition("");
    setQuery("");
    setVisible(pageSize);
    setAnnounce(`${teams[next]} selected. Choose a player, defense, or coach from this franchise.`);
    requestAnimationFrame(() => searchField.current?.focus());
  }

  function lockPick() {
    if (!catalog || !candidate || !target || !legal.some((card) => card.id === candidate.id && card.year === candidate.year)) return;
    const nextPicks = { ...picks, [target.id]: candidate };
    const complete = count + 1 === lineup.length;
    const nextTeam = complete ? null : spinTeam(catalog, format, nextPicks);

    setPicks(nextPicks);
    setCandidate(null);
    setTeam(nextTeam);
    setPosition("");
    setQuery("");
    setVisible(pageSize);
    const drafted = `${candidate.name} drafted. ${count + 1} of ${lineup.length} slots filled.`;
    setAnnounce(nextTeam ? `${drafted} ${teams[nextTeam]} selected for the next pick.` : drafted);
    requestAnimationFrame(() => {
      if (complete) simulateButton.current?.focus();
      else searchField.current?.focus();
    });
  }

  function reset() {
    setCatalog(null);
    setTeam(null);
    setRerolled(false);
    setPicks({});
    setPosition("");
    setQuery("");
    setCandidate(null);
    setResults(null);
    setAnnounce("Choose a new draft.");
  }

  return (
    <main className="mx-auto max-w-6xl px-4 py-6 sm:px-6 sm:py-10">
      <header className="mb-6 rounded-2xl border border-amber-700/70 bg-linear-to-br from-amber-950 via-gray-900 to-gray-950 p-6 sm:p-9">
        <p className="font-semibold text-amber-300">Pretzel Quest</p>
        <h1 className="mt-2 text-4xl font-bold tracking-tight sm:text-6xl">Perfect Season</h1>
        <p className="mt-3 max-w-2xl text-lg leading-relaxed text-gray-200">Spin NFL franchises, build your roster, and see if your team can go 17–0.</p>
      </header>
      <p className="sr-only" role="status">{announce}</p>

      {!catalog ? (
        <section className={panel} aria-labelledby="setup-title">
          <h2 id="setup-title" className="text-2xl font-bold">Set up your draft</h2>
          <div className="my-5 grid gap-5 sm:grid-cols-2">
            <fieldset disabled={loading}>
              <legend className="mb-2 font-semibold">Player pool</legend>
              {(Object.keys(eras) as Era[]).map((key) => (
                <Choice key={key} name="era" checked={era === key} onChange={() => setEra(key)}
                  label={eras[key].label} description={eras[key].description} />
              ))}
            </fieldset>
            <fieldset disabled={loading}>
              <legend className="mb-2 font-semibold">Roster size</legend>
              <Choice name="format" checked={format === "core"} onChange={() => setFormat("core")}
                label="Core Seven" description="QB, RB, WR, TE, a team defense, a defensive player, and head coach." />
              <Choice name="format" checked={format === "full"} onChange={() => setFormat("full")}
                label="Full Team" description="22 starters, including a three-WR offense and nickel defense, plus head coach." />
            </fieldset>
          </div>
          <button type="button" className="action-primary" onClick={start} disabled={loading}>{loading ? "Loading roster…" : "Start draft"}</button>
          {error && <p className="mt-3 text-red-300" role="alert">{error}</p>}
        </section>
      ) : (
        <>
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <p className="font-semibold text-amber-300">{eras[era].label} · {formats[format].label} · {count}/{lineup.length} drafted</p>
            <button type="button" className="action-secondary" onClick={() => {
              if (results || !count || window.confirm("Start over and discard this draft?")) reset();
            }}>{results ? "Play again" : "Start over"}</button>
          </div>
          <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1.55fr)_minmax(0,1fr)]">
            {ratings ? (
              <section className={panel} aria-labelledby="season-title">
                <h2 id="season-title" ref={resultHeading} tabIndex={-1} className="text-3xl font-bold">
                  {results ? (wins === 17 ? "Perfect season · 17–0" : `Final record · ${wins}–${17 - wins}`) : "Your roster is ready"}
                </h2>
                <dl className="my-5 grid grid-cols-2 gap-2 sm:grid-cols-4">
                  {[
                    ["Team OVR", ratings.overall], ["Offense", ratings.offense],
                    ["Defense", ratings.defense], ["Head coach", ratings.coach],
                  ].map(([label, value]) => (
                    <div key={label} className="rounded-lg bg-gray-900 p-3">
                      <dt className="text-gray-200">{label}</dt>
                      <dd className="mt-1 text-2xl font-bold text-amber-300">{Math.round(Number(value))}</dd>
                    </div>
                  ))}
                </dl>
                {results ? (
                  <table className="w-full border-collapse text-left">
                    <caption className="sr-only">17-game season results</caption>
                    <thead><tr className="border-b border-gray-600 text-gray-200">
                      <th scope="col" className="py-2 pr-2">Game</th><th scope="col" className="py-2 pr-2">Opp. OVR</th>
                      <th scope="col" className="py-2 pr-2">Win chance</th><th scope="col" className="py-2">Result</th>
                    </tr></thead>
                    <tbody>{results.map((game) => (
                      <tr key={game.week} className="border-b border-gray-800">
                        <th scope="row" className="py-2 pr-2 font-medium">{game.week}</th>
                        <td className="py-2 pr-2">{game.opponent}</td>
                        <td className="py-2 pr-2">{Math.round(game.chance * 100)}%</td>
                        <td className={game.won ? "py-2 font-semibold text-green-300" : "py-2 font-semibold text-red-300"}>{game.won ? "Win" : "Loss"}</td>
                      </tr>
                    ))}</tbody>
                  </table>
                ) : (
                  <button type="button" ref={simulateButton} className="action-primary" onClick={() => {
                    setResults(simulateSeason(ratings.overall, catalog.opponents, era));
                    requestAnimationFrame(() => resultHeading.current?.focus());
                  }}>Simulate season</button>
                )}
              </section>
            ) : (
              <section className={panel} aria-labelledby="pick-title">
                <h2 id="pick-title" className="text-2xl font-bold">Pick {count + 1} of {lineup.length}</h2>
                {!team ? (
                  <p role="alert" className="my-3 text-gray-200">No eligible franchises remain. Start over to try another draft.</p>
                ) : (
                  <>
                    <div className="my-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-700 bg-amber-950/50 p-4">
                      <p className="text-3xl font-bold text-amber-100">{teams[team]}</p>
                      {canReroll && (
                        <button type="button" className="action-secondary" disabled={rerolled} onClick={rerollTeam}>
                          {rerolled ? "Reroll used" : "Reroll franchise"}
                        </button>
                      )}
                    </div>
                    <div className="grid gap-3 sm:grid-cols-2">
                      <label className="grid gap-1.5 font-semibold">
                        Search {teams[team]}
                        <input ref={searchField} type="search" value={query} onChange={(event) => {
                          setQuery(event.target.value);
                          setVisible(pageSize);
                        }} className="min-w-0 rounded-lg border border-gray-600 bg-gray-900 p-2.5 font-normal" placeholder="Name, year, or position" />
                      </label>
                      <label className="grid gap-1.5 font-semibold">
                        Open slot
                        <select value={position} onChange={(event) => {
                          setPosition(event.target.value);
                          setCandidate(null);
                          setVisible(pageSize);
                        }} className="min-w-0 rounded-lg border border-gray-600 bg-gray-900 p-2.5 font-normal">
                          <option value="">Any open slot</option>
                          {open.map((slot) => <option key={slot.id} value={slot.id}>{positionLabels[slot.position]}{slot.id !== slot.position ? ` ${slot.id.at(-1)}` : ""}</option>)}
                        </select>
                      </label>
                    </div>
                    {candidate && target && (
                      <div className="my-3 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-amber-600 bg-gray-900 p-3">
                        <p><strong>{candidate.name}</strong> · {target.id} · {candidate.rating} OVR</p>
                        <button type="button" ref={lockButton} className="action-primary" onClick={lockPick}>Lock pick</button>
                      </div>
                    )}
                    <p className="my-3 text-gray-200">{filtered.length ? `${filtered.length} available` : "No matching options. Try another search or slot."}</p>
                    <ul className="grid gap-2 sm:grid-cols-2">
                      {filtered.slice(0, visible).map((card) => {
                        const active = candidate?.id === card.id && candidate.year === card.year;
                        return (
                          <li key={`${card.id}-${card.year}-${card.position}`}>
                            <button type="button" aria-pressed={active} onClick={() => {
                              setCandidate(card);
                              requestAnimationFrame(() => lockButton.current?.focus());
                            }}
                              className={`flex h-full w-full items-center justify-between gap-2 rounded-lg border p-3 text-left hover:border-amber-400 ${active ? "border-amber-400 bg-amber-950" : "border-gray-700 bg-gray-900"}`}>
                              <span className="min-w-0"><span className="block font-semibold">{card.name}</span><span className="block text-gray-300">{card.position} · {cardSeason(card)}</span></span>
                              <strong className="text-lg text-amber-300" aria-label={`${card.rating} overall`}>{card.rating}</strong>
                            </button>
                          </li>
                        );
                      })}
                    </ul>
                    {filtered.length > visible && <button type="button" className="action-secondary mt-3" onClick={() => setVisible(visible + pageSize)}>Show more</button>}
                  </>
                )}
              </section>
            )}

            <section className={panel} aria-labelledby="lineup-title">
              <h2 id="lineup-title" className="text-2xl font-bold">Your roster</h2>
              {(["Offense", "Defense", "Coaching"] as const).map((unit) => (
                <div key={unit} className="mt-4">
                  <h3 className="mb-1 font-semibold text-amber-300">{unit}</h3>
                  <dl className="grid gap-1">
                    {lineup.filter((slot) => slot.unit === unit).map((slot) => {
                      const card = picks[slot.id];
                      return (
                        <div key={slot.id} className="flex items-baseline justify-between gap-3 rounded-md bg-gray-900 px-3 py-2">
                          <dt className="min-w-10 font-semibold" title={positionLabels[slot.position]}>{slot.id}</dt>
                          <dd className="text-right text-gray-200">{card ? <>{card.name} <span className="whitespace-nowrap text-amber-300">{card.rating} OVR</span><span className="block text-sm text-gray-300">{teams[card.team]} · {cardSeason(card)}</span></> : "Open"}</dd>
                        </div>
                      );
                    })}
                  </dl>
                </div>
              ))}
            </section>
          </div>
        </>
      )}

      <details className={`mt-4 ${panel}`}>
        <summary className="cursor-pointer text-lg font-semibold">Rules and ratings</summary>
        <div className="mt-3 space-y-3 leading-relaxed text-gray-200">
          <p>A franchise spins automatically when you start a draft and after each pick until your roster is full. A franchise can repeat. Full Team gives you one reroll to replace the current franchise before locking in a pick. Each player or coach can appear once on your roster.</p>
          <p>Ratings run from 60 to 99. In All-Time, a player is eligible for any franchise in their career and uses their highest-rated season. Player grades compare production and playing time by position and season, with career honors and selected historical benchmarks. Coaches get credit for sustained results. Team defenses are rated by season relative to their scoring environment. Current uses a fixed {catalog ? `${catalog.season} Week ${catalog.throughWeek}` : "in-season"} roster snapshot.</p>
          <p>Offense contributes 52% of team OVR, defense 38%, and coaching 10%. QB carries the most weight on offense. Team defense supplies 80% of the Core Seven defensive rating. The simulation draws 17 different opponents from a pool of 32 franchise ratings for the selected player pool and uses the OVR difference to calculate each game’s win chance. Opponent ratings are calibrated by era so a 97 OVR roster is favored to go 17–0 across random schedules.</p>
          <p>Sources include <a className="text-amber-300 underline" href="https://github.com/nflverse/nflverse-data">nflverse rosters and stats</a> (CC BY 4.0), <a className="text-amber-300 underline" href="https://github.com/nflverse/nfldata">nflverse game results</a>, <a className="text-amber-300 underline" href="https://github.com/fivethirtyeight/nfl-elo-game">FiveThirtyEight historical scores</a>, and <a className="text-amber-300 underline" href="https://github.com/spatto12/NFLCoaches">NFLCoaches historical records</a>. Rating benchmarks include the <a className="text-amber-300 underline" href="https://www.nfl.com/100/all-time-team/roster.html">NFL 100 All-Time Team</a> and <a className="text-amber-300 underline" href="https://amp.nfl.com/news/2025-all-pro-team-matthew-stafford-bijan-robinson-jaxon-smith-njigba-highlight-roster">AP All-Pro selections</a>. Pre-1966 coach coverage is selective. The player exclusions used in <a className="text-amber-300 underline" href="/draft-duel">Draft Duel</a> also apply here.</p>
        </div>
      </details>
    </main>
  );
}

function Choice({ name, label, description, checked, onChange }: {
  name: string; label: string; description: string; checked: boolean; onChange: () => void;
}) {
  return (
    <label className={`mb-2 flex cursor-pointer items-start gap-3 rounded-lg border p-3 ${checked ? "border-amber-400 bg-amber-950/60" : "border-gray-700 bg-gray-900"}`}>
      <input className="mt-1 size-5 shrink-0 accent-amber-400" type="radio" name={name} checked={checked} onChange={onChange} />
      <span><span className="block font-semibold">{label}</span><span className="block text-gray-300">{description}</span></span>
    </label>
  );
}
