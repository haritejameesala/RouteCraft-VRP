"use client";

import { useEffect, useMemo } from "react";
import L from "leaflet";
import {
  MapContainer,
  Marker,
  Popup,
  Polyline,
  TileLayer,
  useMap,
  useMapEvents
} from "react-leaflet";
import type { Depot, Location, RouteResult } from "@/lib/types";

const TILE_URL = process.env.NEXT_PUBLIC_TILE_URL ?? "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png";
const TILE_ATTRIBUTION = process.env.NEXT_PUBLIC_TILE_ATTRIBUTION ?? '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';
const ROUTE_COLORS = ["#2d6a4f", "#b17d35", "#3d6b8a", "#9a5d4e", "#66734d", "#6b6686"];

function makePin(kind: "depot" | "customer") {
  const letter = kind === "depot" ? "D" : "C";
  return L.divIcon({
    className: "routecraft-pin-shell",
    html: '<span class="routecraft-pin routecraft-pin--' + kind + '">' + letter + "</span>",
    iconSize: [30, 30],
    iconAnchor: [15, 15]
  });
}

function MapClickHandler({ onMapClick, enabled }: { onMapClick: (lat: number, lon: number) => void; enabled: boolean }) {
  useMapEvents({
    click(event) {
      if (enabled) onMapClick(event.latlng.lat, event.latlng.lng);
    }
  });
  return null;
}

function FitLocations({ locations }: { locations: Location[] }) {
  const map = useMap();
  useEffect(() => {
    if (locations.length === 0) return;
    if (locations.length === 1) {
      map.setView([locations[0].latitude, locations[0].longitude], 13);
      return;
    }
    const bounds = L.latLngBounds(locations.map((item) => [item.latitude, item.longitude] as [number, number]));
    map.fitBounds(bounds.pad(0.18), { maxZoom: 14, animate: true });
  }, [locations, map]);
  return null;
}

export default function RouteMap({
  depots,
  customers,
  routes,
  placementMode,
  onMapClick
}: {
  depots: Depot[];
  customers: Location[];
  routes: RouteResult[];
  placementMode: "depot" | "customer" | null;
  onMapClick: (lat: number, lon: number) => void;
}) {
  const allLocations = useMemo(() => [...depots, ...customers], [depots, customers]);
  const depotPin = useMemo(() => makePin("depot"), []);
  const customerPin = useMemo(() => makePin("customer"), []);

  return (
    <MapContainer center={[20.5937, 78.9629]} zoom={5} scrollWheelZoom className="h-full w-full">
      <TileLayer url={TILE_URL} attribution={TILE_ATTRIBUTION} maxZoom={19} />
      <MapClickHandler enabled={placementMode !== null} onMapClick={onMapClick} />
      <FitLocations locations={allLocations} />
      {depots.map((depot) => (
        <Marker key={depot.id} position={[depot.latitude, depot.longitude]} icon={depotPin}>
          <Popup>
            <strong>{depot.name}</strong><br />Depot · {depot.dedicated_vehicles} dedicated · {depot.max_adhoc_vehicles} ad-hoc
          </Popup>
        </Marker>
      ))}
      {customers.map((customer) => (
        <Marker key={customer.id} position={[customer.latitude, customer.longitude]} icon={customerPin}>
          <Popup>
            <strong>{customer.name}</strong><br />Demand: {customer.demand}
          </Popup>
        </Marker>
      ))}
      {routes.map((route, routeIndex) => (
        <span key={String(route.depot_id) + "-" + String(routeIndex)}>
          {route.geometry.slice(0, -1).map((point, segmentIndex) => {
            const isFallback = route.geometry_segments_fallback[segmentIndex] ?? false;
            return (
              <Polyline
                key={String(routeIndex) + "-" + String(segmentIndex)}
                positions={[point, route.geometry[segmentIndex + 1]]}
                pathOptions={{
                  color: ROUTE_COLORS[routeIndex % ROUTE_COLORS.length],
                  weight: 4,
                  opacity: isFallback ? 0.65 : 0.9,
                  dashArray: isFallback ? "6 7" : undefined
                }}
              />
            );
          })}
        </span>
      ))}
    </MapContainer>
  );
}
