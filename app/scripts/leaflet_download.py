
import numpy as np
import xarray as xr
from rasterio.io import MemoryFile
from rasterio.transform import from_origin

from app.auth.scripts.check_user import (
    _checkDataAccess,
    _checkExtraction,
    _ckeckAnalysis
)
from app.dst_api.scripts.netcdf import extract_netcdf_bbox
from app.dst_api.scripts.shapefiles import (
    read_shapefiles,
    extract_polygons_griddata
)
from ._global import GLOBAL_CONFIG
from .maproom_items import parse_config_yaml_file


def check_leaflet_data_access(endpoint, params, user):
    download_type = 'analysis'

    if endpoint in [
        'climate_analysis.climate_analysis_map',
        'agriculture_analysis.agriculture_analysis_map'
    ]:
        if params.get('mapPage') == 'crops-suitability' and (
            endpoint == 'agriculture_analysis.agriculture_analysis_map'
        ):
            if params.get('mvariable') != 'suitability':
                download_type = 'rawdata'
        else:
            map_type = params['mapType']

            if map_type in ['rawdata', 'climatology']:
                download_type = map_type
            elif map_type != 'anomaly':
                raise ValueError()

    elif endpoint == 'climate_monitoring.climate_monitoring_map':
        if params['map_variable'] in [
            'rain_dek', 'rain_mon', 'rain_seas', 'rain_cumul'
        ]:
            download_type = 'rawdata'

    elif endpoint not in [
        'climate_analysis.climate_analysis_telecon_map',
        'climate_forecast.climate_forecast_seas_map',
        'climate_forecast.climate_forecast_monthly_map',
        'climate_forecast.climate_forecast_10days_map',
        'climate_projection.climate_projection_seasonal_map',
        'climate_projection.climate_projection_agreement_map',
        'climate_projection.climate_projection_spi_map',
        'health_malaria.health_wasp_map',
        'health_malaria.health_cmst_map'
    ]:
        raise PermissionError()

    ret = _checkDataAccess(user, download_type)
    if ret['status'] == -1:
        raise PermissionError()

    if download_type == 'analysis':
        ret = _ckeckAnalysis(user, params)
        if ret['status'] == -1:
            raise PermissionError()


def get_leaflet_grid(data, area, user):
    lon = np.asarray(data['lon'], dtype=float)
    lat = np.asarray(data['lat'], dtype=float)
    grid = np.ma.asarray(data['data'], dtype=float)
    grid = np.ma.masked_invalid(np.squeeze(grid))

    if grid.shape != (len(lat), len(lon)) or min(grid.shape) < 2:
        raise ValueError()

    # longitude from west to east
    if lon[0] > lon[-1]:
        lon = lon[::-1]
        grid = grid[:, ::-1]

    # latitude from north to south
    if lat[0] < lat[-1]:
        lat = lat[::-1]
        grid = grid[::-1, :]

    dx = float(np.diff(lon).mean())
    dy = float(-np.diff(lat).mean())

    if dx <= 0 or dy <= 0:
        raise ValueError()

    if not np.allclose(np.diff(lon), dx, atol=1e-5):
        raise ValueError()
    if not np.allclose(np.diff(lat), -dy, atol=1e-5):
        raise ValueError()

    # visible leaflet area
    out = extract_netcdf_bbox(
        {
            'lon': lon,
            'lat': lat,
            'data': grid
        },
        area
    )

    polygons = area['polygons']
    if not isinstance(polygons, list) or len(polygons) > 2:
        raise ValueError()

    # extraction permission
    if polygons:
        params = {
            'geomExtract': 'polygons',
            'shpSource': 'default'
        }
    elif out['data'].shape == grid.shape:
        params = {'geomExtract': 'original'}
    else:
        params = {'geomExtract': 'rectangle'}

    ret = _checkExtraction(user, params)
    if ret['status'] == -1:
        raise PermissionError()

    if not out['data'].count():
        raise ValueError()

    # selected region and polygon
    if polygons:
        layers = parse_config_yaml_file(
            GLOBAL_CONFIG['app_dir'],
            'subdivision-config.yaml'
        )

        for polygon in polygons:
            subdiv = layers['subdivision'][polygon['subdivision']]
            shp = read_shapefiles(subdiv['file'])

            if shp['status'] == -1:
                raise ValueError()

            out = extract_polygons_griddata(
                out,
                shp['shp'],
                subdiv['field'],
                polygon['field']
            )

        # remove empty rows and columns
        iy, ix = np.where(~np.ma.getmaskarray(out['data']))

        if len(ix) == 0:
            raise ValueError()

        rows = slice(iy.min(), iy.max() + 1)
        cols = slice(ix.min(), ix.max() + 1)

        out['lon'] = out['lon'][cols]
        out['lat'] = out['lat'][rows]
        out['data'] = out['data'][rows, cols]

    out['dx'] = dx
    out['dy'] = dy

    return data | out


def create_leaflet_file(bands, file_format):
    data = bands[0]
    lon = data['lon']
    lat = data['lat']
    dx = data['dx']
    dy = data['dy']

    attrs = {
        'date': str(data['date']),
        'analysis': str(data['mapType'])
    }

    # GeoTIFF
    if file_format == 'tif':
        transform = from_origin(
            lon[0] - dx / 2,
            lat[0] + dy / 2,
            dx, dy
        )

        with MemoryFile() as memfile:
            with memfile.open(
                driver='GTiff',
                height=len(lat),
                width=len(lon),
                count=len(bands),
                dtype='float64',
                crs='EPSG:4326',
                transform=transform,
                nodata=np.nan,
                compress='deflate'
            ) as dst:
                dst.update_tags(**attrs)

                for i, band in enumerate(bands, 1):
                    dst.write(band['data'].filled(np.nan), i)
                    dst.set_band_description(
                        i, str(band['longname'])
                    )
                    dst.update_tags(
                        i,
                        variable=str(band['varid']),
                        units=str(band['units'])
                    )

            return memfile.read(), 'image/tiff'

    # NetCDF
    ds = xr.Dataset(
        coords={'lon': lon, 'lat': lat},
        attrs=attrs
    )

    ds.lon.attrs = {
        'standard_name': 'longitude',
        'units': 'degrees_east'
    }
    ds.lat.attrs = {
        'standard_name': 'latitude',
        'units': 'degrees_north'
    }

    for band in bands:
        name = str(band['varid'])
        if not name.isidentifier() or name in ['lon', 'lat']:
            name = 'clim_var'

        ds[name] = (
            ('lat', 'lon'),
            band['data'].filled(np.nan)
        )
        ds[name].attrs = {
            'long_name': str(band['longname']),
            'units': str(band['units'])
        }

    return bytes(ds.to_netcdf(engine='scipy')), 'application/netcdf'

    