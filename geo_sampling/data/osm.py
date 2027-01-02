"""OpenStreetMap data provider via BBBike.org."""

import os
import time
import zipfile
from itertools import pairwise
from urllib.parse import urlencode

import pyproj
import requests
import shapefile
import utm
from bs4 import BeautifulSoup
from shapely import get_parts
from shapely.geometry import LineString, MultiPolygon, Polygon

from .._types import BoundingBox, RoadSegment


class OSMProvider:
    """Provider for OpenStreetMap data via BBBike.org extract service."""

    BBBIKE_BASE_URL = "https://extract.bbbike.org"
    MAX_EXTRACT_POINTS = 300
    MAX_WAIT_TIME = 50  # seconds

    def __init__(self, data_dir: str = "data"):
        """Initialize OSM provider.

        Args:
            data_dir: Directory to store downloaded data
        """
        self.data_dir = data_dir
        os.makedirs(data_dir, exist_ok=True)

    def generate_extract_url(
        self,
        region_polygon: Polygon | MultiPolygon,
        region_name: str,
        bbox: BoundingBox,
    ) -> str:
        """Generate BBBike extract URL for a polygon region.

        Args:
            region_polygon: Shapely polygon defining the region
            region_name: Name for the extract
            bbox: Bounding box coordinates

        Returns:
            BBBike extract URL
        """
        # Simplify polygon to reduce points if needed
        simplified_polygon = self._simplify_polygon_for_bbbike(region_polygon)

        # Convert polygon to coordinate string format
        coords = []
        for x, y in simplified_polygon.exterior.coords[
            :-1
        ]:  # Skip last duplicate point
            coords.append(f"{x:.3f},{y:.3f}")

        # Build URL parameters
        params = {
            "sw_lng": bbox.min_long,
            "sw_lat": bbox.min_lat,
            "ne_lng": bbox.max_long,
            "ne_lat": bbox.max_lat,
            "coords": "|".join(coords),
            "format": "shp.zip",
            "city": region_name.lower().replace(" ", "_"),
        }

        return f"{self.BBBIKE_BASE_URL}/?{urlencode(params)}"

    def submit_extract_request(self, extract_url: str) -> str:
        """Submit extract request to BBBike and get job ID.

        Args:
            extract_url: BBBike extract URL

        Returns:
            Extract job ID for checking status

        Raises:
            RuntimeError: BBBike did not return an extract ID.
        """
        print("Submitting extract request...")
        response = requests.get(extract_url, timeout=30)
        response.raise_for_status()

        # Parse response to get extract ID
        soup = BeautifulSoup(response.text, "html.parser")

        # Look for extract ID in various possible locations
        extract_id = None

        # Check for redirect or confirmation page
        for link in soup.find_all("a", href=True):
            href = str(link["href"])
            if "extract" in href and "id=" in href:
                # Extract ID from URL parameter
                extract_id = href.split("id=")[1].split("&")[0]
                break

        if not extract_id:
            # Look for extract ID in text
            text = response.text
            if "extract/" in text:
                for line in text.split("\n"):
                    if "extract/" in line:
                        # Try to extract ID from line
                        parts = line.split("extract/")
                        if len(parts) > 1:
                            extract_id = parts[1].split("/")[0].split('"')[0]
                            break

        if not extract_id:
            raise RuntimeError("Could not determine extract ID from BBBike response")

        print(f"Extract job submitted with ID: {extract_id}")
        return extract_id

    def check_extract_status(self, extract_id: str) -> str | None:
        """Check status of BBBike extract job.

        Args:
            extract_id: Job ID from submit_extract_request

        Returns:
            Download URL if ready, None if still processing
        """
        status_url = f"https://download.bbbike.org/osm/extract/{extract_id}/"

        try:
            response = requests.get(status_url, timeout=10)
            response.raise_for_status()

            # Look for download links
            soup = BeautifulSoup(response.text, "html.parser")

            for link in soup.find_all("a", href=True):
                href = str(link["href"])
                if href.endswith(".zip") and "shp" in href:
                    # Found download link
                    download_url = (
                        f"https://download.bbbike.org{href}"
                        if href.startswith("/")
                        else href
                    )
                    return download_url

            return None  # Still processing

        except Exception as e:
            print(f"Warning: Could not check extract status: {e}")
            return None

    def download_osm_data(
        self,
        region_polygon: Polygon | MultiPolygon,
        region_name: str,
        bbox: BoundingBox,
    ) -> str:
        """Download OSM data for a region and return path to road shapefile.

        Args:
            region_polygon: Shapely polygon defining region
            region_name: Name for the extract
            bbox: Bounding box coordinates

        Returns:
            Path to the roads shapefile (without .shp extension)

        Raises:
            TimeoutError: The extract did not finish in time.
            FileNotFoundError: The archive contains no roads shapefile.
        """
        # Generate extract URL
        extract_url = self.generate_extract_url(region_polygon, region_name, bbox)
        print(f"Extract URL: {extract_url}")

        # Submit extract request
        extract_id = self.submit_extract_request(extract_url)

        # Wait for extract to complete
        print("Waiting for extract to complete...")
        download_url = None

        for _attempt in range(self.MAX_WAIT_TIME):
            download_url = self.check_extract_status(extract_id)
            if download_url:
                break
            time.sleep(1)

        if not download_url:
            raise TimeoutError(
                f"Extract did not complete within {self.MAX_WAIT_TIME} seconds"
            )

        # Download and extract data
        print(f"Downloading from: {download_url}")
        zip_filename = f"{region_name.replace(' ', '_')}_osm.zip"
        zip_path = os.path.join(self.data_dir, zip_filename)

        self._download_file(download_url, zip_path)

        # Extract zip file
        extract_dir = os.path.join(
            self.data_dir, f"{region_name.replace(' ', '_')}_osm"
        )
        with zipfile.ZipFile(zip_path, "r") as zip_ref:
            zip_ref.extractall(extract_dir)

        # Find roads shapefile
        roads_shapefile = os.path.join(extract_dir, "roads")
        if not os.path.exists(f"{roads_shapefile}.shp"):
            raise FileNotFoundError("Roads shapefile not found in extracted data")

        return roads_shapefile

    def extract_road_segments(
        self,
        shapefile_path: str,
        road_types: list[str] | None = None,
        segment_length: int = 500,
        *,
        boundary: Polygon | MultiPolygon | None = None,
    ) -> list[RoadSegment]:
        """Extract road segments from OSM shapefile.

        Args:
            shapefile_path: Path to roads shapefile (without .shp)
            road_types: List of road types to include (None = all)
            segment_length: Target segment length in meters
            boundary: Optional region for clipping local WGS84 roads

        Returns:
            List of RoadSegment objects
        """
        sf = shapefile.Reader(shapefile_path)

        # Get field names
        field_names = [field[0] for field in sf.fields[1:]]

        type_index = next(
            (
                field_names.index(key)
                for key in ("type", "fclass")
                if key in field_names
            ),
            None,
        )
        segments = []
        segment_id = 1

        for record in sf.iterShapeRecords():
            shape = record.shape
            rec = record.record
            if shape is None or rec is None:
                continue

            # Extract road metadata
            osm_id = str(
                rec[field_names.index("osm_id")] if "osm_id" in field_names else ""
            )
            osm_name = str(
                rec[field_names.index("name")] if "name" in field_names else ""
            )
            osm_type = str(rec[type_index]) if type_index is not None else "unknown"

            # Filter by road type if specified
            if road_types and osm_type not in road_types:
                continue

            # Skip non-linestring shapes
            if shape.shapeType not in [3, 13]:  # Polyline, PolylineZ
                continue

            # A multipart road has no edge between the end of one part
            # and the start of the next. Clip and split each part separately.
            offsets = [*shape.parts, len(shape.points)]
            split_segments = []
            for start, stop in pairwise(offsets):
                line = LineString([(p[0], p[1]) for p in shape.points[start:stop]])
                clipped = line if boundary is None else line.intersection(boundary)
                for piece in get_parts(clipped):
                    if isinstance(piece, LineString) and not piece.is_empty:
                        split_segments.extend(
                            self._split_linestring(piece, segment_length)
                        )

            for segment_line, length_m in split_segments:
                coords = list(segment_line.coords)
                start_point = coords[0]
                end_point = coords[-1]

                segments.append(
                    RoadSegment(
                        segment_id=segment_id,
                        osm_id=osm_id,
                        osm_name=osm_name,
                        osm_type=osm_type,
                        start_lat=start_point[1],
                        start_long=start_point[0],
                        end_lat=end_point[1],
                        end_long=end_point[0],
                        length_m=length_m,
                    )
                )

                segment_id += 1

        return segments

    def _simplify_polygon_for_bbbike(self, polygon: Polygon | MultiPolygon) -> Polygon:
        """Simplify polygon to meet BBBike point limit."""
        if not isinstance(polygon, Polygon):
            raise ValueError("BBBike requires a single connected region polygon")
        if polygon.interiors:
            raise ValueError("BBBike cannot represent holes in a region polygon")
        if len(polygon.exterior.coords) <= self.MAX_EXTRACT_POINTS:
            return polygon

        # Progressively increase tolerance until we're under the limit
        tolerance = 0.001
        simplified = polygon

        while (
            len(simplified.exterior.coords) > self.MAX_EXTRACT_POINTS
            and tolerance < 0.1
        ):
            candidate = polygon.simplify(tolerance)
            if not isinstance(candidate, Polygon):
                break
            simplified = candidate
            tolerance *= 1.5

        return simplified

    def _split_linestring(
        self, line: LineString, segment_length: int
    ) -> list[tuple[LineString, float]]:
        """Split a LineString into segments of specified length.

        Returns each piece with its length along the road in meters. The piece
        itself is the straight line between its end points, which is shorter
        than the road wherever the road bends.
        """
        if segment_length <= 0:
            raise ValueError("Segment length must be positive")
        if line.length == 0:
            return []

        # Convert to UTM for accurate distance calculations
        # Use the centroid to determine UTM zone
        centroid = line.centroid
        zone_number, zone_letter = utm.from_latlon(centroid.y, centroid.x)[2:4]

        # Create transformer to UTM
        hemisphere = "south" if centroid.y < 0 else "north"
        utm_crs = f"+proj=utm +zone={zone_number} +{hemisphere} +datum=WGS84"
        transformer = pyproj.Transformer.from_crs("EPSG:4326", utm_crs, always_xy=True)

        # Transform to UTM
        utm_coords = [transformer.transform(x, y) for x, y in line.coords]
        utm_line = LineString(utm_coords)

        segments = []
        current_distance = 0
        total_length = utm_line.length

        # Stop short of a sliver left over from floating-point addition.
        while total_length - current_distance > 1e-6:
            # Get start point
            start_point = utm_line.interpolate(current_distance)

            # Get end point (or line end if remaining distance < segment_length)
            end_distance = min(current_distance + segment_length, total_length)
            end_point = utm_line.interpolate(end_distance)

            # Create segment
            segment = LineString([start_point.coords[0], end_point.coords[0]])

            # Transform back to WGS84
            wgs84_coords = []
            for x, y in segment.coords:
                lat, lon = utm.to_latlon(x, y, zone_number, zone_letter)
                wgs84_coords.append((lon, lat))

            segments.append(
                (LineString(wgs84_coords), float(end_distance - current_distance))
            )
            current_distance = end_distance

        return segments

    def _download_file(self, url: str, local_path: str) -> None:
        """Download a file from URL to local path."""
        response = requests.get(url, timeout=60, stream=True)
        response.raise_for_status()

        with open(local_path, "wb") as f:
            for chunk in response.iter_content(chunk_size=8192):
                f.write(chunk)
