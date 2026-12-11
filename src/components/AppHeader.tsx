"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { supabase } from "@/lib/supabaseClient";
import type { User } from "@supabase/supabase-js";

type ProfileRow = {
  user_id: string;
  display_name: string | null;
  is_admin: boolean | null;
};

const picksSections = [
  { href: "/week", label: "Weekly Picks", paths: ["/week"] },
  { href: "/my-picks", label: "Season Summary", paths: ["/my-picks"] },
  { href: "/power-rankings", label: "Model Center", paths: ["/power-rankings", "/model"] },
];

function NavLink({
  href,
  label,
  onSelect,
  active = false,
  current = false,
}: {
  href: string;
  label: string;
  onSelect?: () => void;
  active?: boolean;
  current?: boolean;
}) {
  return (
    <Link
      href={href}
      onClick={onSelect}
      aria-current={current ? "page" : active ? "location" : undefined}
      className={`flex min-h-11 items-center whitespace-nowrap rounded-lg px-3 py-2 text-sm hover:bg-gray-800 ${active ? "bg-gray-900 font-semibold text-amber-300" : "text-gray-200"}`}
    >
      {label}
    </Link>
  );
}

export default function AppHeader() {
  const pathname = usePathname();
  const activePicksSection = picksSections.find(({ paths }) =>
    paths.some((path) => pathname === path || pathname.startsWith(`${path}/`))
  );

  const [user, setUser] = useState<User | null>(null);
  const [displayName, setDisplayName] = useState("");
  const [isAdmin, setIsAdmin] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);

  async function loadProfile(u: User | null) {
    if (!u) {
      setDisplayName("");
      setIsAdmin(false);
      return;
    }

    const fallback = u.email?.split("@")[0] ?? "User";

    const { data: profile, error } = await supabase
      .from("profiles")
      .select("user_id, display_name, is_admin")
      .eq("user_id", u.id)
      .maybeSingle();

    const typedProfile = profile as unknown as ProfileRow | null;

    if (error || !typedProfile) {
      setDisplayName(fallback);
      setIsAdmin(false);
      return;
    }

    setDisplayName(typedProfile.display_name ?? fallback);
    setIsAdmin(Boolean(typedProfile.is_admin));
  }

  useEffect(() => {
    supabase.auth.getUser().then(({ data }) => {
      const u = data?.user ?? null;
      setUser(u);
      loadProfile(u);
    });

    const { data: listener } = supabase.auth.onAuthStateChange(
      (_event, session) => {
        const u = session?.user ?? null;
        setUser(u);

        // Supabase holds an auth lock while this callback runs. Defer any
        // follow-up API call so sign-in can finish before loading the profile.
        setTimeout(() => {
          void loadProfile(u);
        }, 0);
      }
    );

    return () => {
      listener.subscription.unsubscribe();
    };
  }, []);

  const userLabel =
    displayName || (user?.email ? user.email.split("@")[0] : "User");

  return (
    <>
      <header className="sticky top-0 z-10 border-b border-gray-800 bg-black/80 backdrop-blur">
        <div className="mx-auto max-w-6xl px-4 py-3 lg:flex lg:items-center lg:justify-between lg:gap-4">
          <div className="flex items-center justify-between lg:shrink-0">
            <Link href="/" className="whitespace-nowrap text-base font-semibold tracking-tight" onClick={() => setMenuOpen(false)}>
              <span aria-hidden="true" className="mr-1.5">🥨</span>
              Pretzel Quest
            </Link>
            <div className="ml-3 flex items-center gap-2 lg:hidden">
              {!user ? (
                <Link
                  href="/login"
                  onClick={() => setMenuOpen(false)}
                  className="action-secondary"
                >
                  Login
                </Link>
              ) : null}
              <button
                type="button"
                className="action-secondary"
                aria-expanded={menuOpen}
                aria-controls="site-menu"
                onClick={() => setMenuOpen((open) => !open)}
              >
                {menuOpen ? "Close" : "Menu"}
              </button>
            </div>
          </div>

          <div
            id="site-menu"
            className={`${menuOpen ? "flex" : "hidden"} mt-3 flex-col gap-3 border-t border-gray-800 pt-3 lg:mt-0 lg:flex lg:min-w-0 lg:flex-row lg:items-center lg:justify-end lg:border-0 lg:pt-0`}
          >
            <nav className="flex flex-col gap-1 lg:shrink-0 lg:flex-row lg:flex-nowrap lg:items-center" aria-label="Primary">
              <NavLink href="/week" label="Picks" active={Boolean(activePicksSection)} onSelect={() => setMenuOpen(false)} />
              <NavLink href="/perfect-season" label="Undefeated" active={pathname === "/perfect-season"} current={pathname === "/perfect-season"} onSelect={() => setMenuOpen(false)} />
              <NavLink href="/draft-duel" label="Duel" active={pathname === "/draft-duel"} current={pathname === "/draft-duel"} onSelect={() => setMenuOpen(false)} />
              <NavLink href="/roster-rescue" label="Rescue" active={pathname === "/roster-rescue"} current={pathname === "/roster-rescue"} onSelect={() => setMenuOpen(false)} />
              <NavLink href="/two-minute-drill" label="Drill" active={pathname === "/two-minute-drill"} current={pathname === "/two-minute-drill"} onSelect={() => setMenuOpen(false)} />
              <NavLink href="/postseason" label="Postseason" active={pathname === "/postseason"} current={pathname === "/postseason"} onSelect={() => setMenuOpen(false)} />
              <NavLink href="/leaderboard" label="Leaderboard" active={pathname === "/leaderboard"} current={pathname === "/leaderboard"} onSelect={() => setMenuOpen(false)} />
              {isAdmin ? <NavLink href="/admin" label="Admin" active={pathname === "/admin"} current={pathname === "/admin"} onSelect={() => setMenuOpen(false)} /> : null}
            </nav>

            {user ? (
              <div className="flex flex-wrap items-center gap-2 border-t border-gray-800 pt-3 lg:min-w-0 lg:flex-nowrap lg:border-0 lg:pt-0">
                <Link
                  href="/profile"
                  onClick={() => setMenuOpen(false)}
                  className="mr-auto rounded-lg px-3 py-2 text-sm text-gray-300 hover:bg-gray-800 hover:text-white lg:mr-0 lg:min-w-0 lg:max-w-32 lg:truncate"
                >
                  {userLabel}
                </Link>

                <button
                  type="button"
                  onClick={async () => {
                    await supabase.auth.signOut();
                    window.location.assign("/");
                  }}
                  className="action-secondary shrink-0"
                >
                  Logout
                </button>
              </div>
            ) : (
              <Link
                href="/login"
                onClick={() => setMenuOpen(false)}
                className="action-secondary hidden lg:inline-flex"
              >
                Login
              </Link>
            )}
          </div>
        </div>
      </header>
      {activePicksSection ? (
        <div className="border-b border-gray-800 bg-gray-950">
          <nav aria-label="Picks sections" className="mx-auto flex max-w-6xl flex-wrap gap-x-2 px-4">
            {picksSections.map((section) => {
              const active = section === activePicksSection;
              return (
                <Link
                  key={section.href}
                  href={section.href}
                  aria-current={active ? (pathname === section.href ? "page" : "location") : undefined}
                  className={`inline-flex min-h-11 items-center border-b-2 px-2 text-sm font-medium sm:px-3 ${active ? "border-amber-400 text-amber-300" : "border-transparent text-gray-300 hover:bg-gray-900 hover:text-white"}`}
                >
                  {section.label}
                </Link>
              );
            })}
          </nav>
        </div>
      ) : null}
    </>
  );
}
