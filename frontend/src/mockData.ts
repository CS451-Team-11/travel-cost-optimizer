import { City } from "./types"
export const CITIES: City[] = [
  {
    id: "los-angeles",
    label: "Los Angeles, CA",
    latitude: 34.0522,
    longitude: -118.2437,
    gasPrice: 4.89,
    evRate: 0.43,
  },
  {
    id: "las-vegas",
    label: "Las Vegas, NV",
    latitude: 36.1699,
    longitude: -115.1398,
    gasPrice: 4.21,
    evRate: 0.39,
  },
  {
    id: "phoenix",
    label: "Phoenix, AZ",
    latitude: 33.4484,
    longitude: -112.074,
    gasPrice: 3.98,
    evRate: 0.41,
  },
  {
    id: "salt-lake-city",
    label: "Salt Lake City, UT",
    latitude: 40.7608,
    longitude: -111.891,
    gasPrice: 3.74,
    evRate: 0.36,
  },
  {
    id: "denver",
    label: "Denver, CO",
    latitude: 39.7392,
    longitude: -104.9903,
    gasPrice: 3.59,
    evRate: 0.38,
  },
]

// TODO: replace with the origin/destination chosen via Places autocomplete.
export const SAMPLE_ROUTE = {
  origin: CITIES[0],
  destination: CITIES[1],
}
