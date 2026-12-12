import { getCountries, getCountryCallingCode, type CountryCode } from "libphonenumber-js";

const displayNames = new Intl.DisplayNames(["en"], { type: "region" });

export const countries = getCountries()
  .map((id) => ({
    id,
    name: displayNames.of(id) ?? id,
    code: getCountryCallingCode(id),
  }))
  .sort((a, b) => a.name.localeCompare(b.name, "en"));

export type Country = (typeof countries)[number];

export function flagClass(id: CountryCode) {
  const flag = id === "AC" ? "sh-ac" : id === "TA" ? "sh-ta" : id.toLowerCase();
  return `fi fi-${flag}`;
}
