import { STARTER_SEARCH } from "./houseChooser";

/** Large links, so a house can be picked in a headset browser without typing. */
export function HouseList({ houses, asked }: { houses: readonly string[]; asked: string | null }) {
  return <div className="viewer-empty house-list">
    <h2>{asked ? `There is no house called “${asked.slice(0, 60)}” here` : "Which house do you want to open?"}</h2>
    <p>{houses.length ? "Choose a house. You can save its page as a bookmark afterwards."
      : "No published houses were found for you here. Publish one from PlanReader, or sign in, then open this page again."}</p>
    <nav aria-label="Houses">
      {houses.map(house => <a key={house} href={`?workspace=${encodeURIComponent(house)}`}>{house.toUpperCase()}</a>)}
      <a className="house-starter" href={STARTER_SEARCH}>Starter house (practice)</a>
    </nav>
  </div>;
}
