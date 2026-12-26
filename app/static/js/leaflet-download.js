function downloadLeafletMap(map = MAP_BE) {
    if (map === undefined || typeof domtoimage === 'undefined') {
        return;
    }

    const mapContainer = map.getContainer();
    const hiddenSelectors = [
        '.leaflet-bottom.leaflet-left > *',
        '#container-map-navigation > *',
        '.leaflet-bottom.leaflet-right > .leaflet-control-attribution'
    ];

    function hideMapControlsForExport() {
        const hiddenElements = [];

        hiddenSelectors.forEach((selector) => {
            document.querySelectorAll(selector).forEach((element) => {
                hiddenElements.push({
                    element: element,
                    visibility: element.style.visibility
                });
                element.style.visibility = 'hidden';
            });
        });

        return hiddenElements;
    }

    function restoreMapControlsAfterExport(hiddenElements) {
        hiddenElements.forEach((item) => {
            item.element.style.visibility = item.visibility;
        });
    }

    function waitForVisibleMap(callback) {
        map.invalidateSize(false);
        setTimeout(callback, 250);
    }

    function saveDataUrl(dataUrl, filename) {
        const link = document.createElement('a');
        link.download = filename;
        link.href = dataUrl;
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
    }

    $('#map-control-save')
        .off('click.downLeafletMap')
        .on('click.downLeafletMap', () => {
            const hiddenElements = hideMapControlsForExport();

            waitForVisibleMap(() => {
                // preserve colobar styles from map
                const preserveSelectors = [
                    '.leaflet-colorbar',
                    '.leaflet-colorbar table.ckeyh',
                    '.leaflet-colorbar table.ckeyh tr',
                    '.leaflet-colorbar table.ckeyh th',
                    '.leaflet-colorbar table.ckeyh td'
                ];

                const preservedStyles = [];

                preserveSelectors.forEach(selector => {
                    // 
                    document.querySelectorAll(selector).forEach(el => {
                        preservedStyles.push({
                            element: el,
                            style: el.getAttribute('style')
                        });

                        const computed = window.getComputedStyle(el);
                        const properties = [
                            'display', 'position', 'left', 'right', 'top', 'bottom',
                            'width', 'height', 'minWidth', 'minHeight', 'maxWidth', 'maxHeight',
                            'margin', 'padding',
                            'background', 'backgroundColor', 'backgroundImage',
                            'border', 'borderTop', 'borderRight', 'borderBottom', 'borderLeft',
                            'borderCollapse', 'borderSpacing', 'borderRadius',
                            'boxShadow',
                            'font', 'fontSize', 'fontFamily', 'fontWeight', 'lineHeight',
                            'color', 'textAlign', 'verticalAlign', 'whiteSpace',
                            'opacity', 'zIndex'
                        ];
                        properties.forEach(prop => {
                            if (selector === '.leaflet-colorbar') {
                                // console.log(`${prop}: ${computed[prop]}`);
                                if (prop === 'height') {
                                    el.style[prop] = '65px';
                                } else {
                                    el.style[prop] = computed[prop];
                                }
                            } else {
                                el.style[prop] = computed[prop];
                            }
                        });
                    });
                });
                // 
                // Put colorbar at bottom right because attribution is hidden
                const colorbar = document.querySelector('.leaflet-colorbar');
                if (colorbar) {
                    colorbar.style.position = 'absolute';
                    colorbar.style.right = '0px';
                    colorbar.style.left = 'auto';
                    colorbar.style.bottom = '0px';
                    colorbar.style.top = 'auto';
                    colorbar.style.zIndex = '1000';
                }

                // 
                domtoimage.toPng(mapContainer, {
                    cacheBust: true,
                    bgcolor: '#ffffff',
                    width: mapContainer.offsetWidth,
                    height: mapContainer.offsetHeight,
                    style: {
                        transform: 'none'
                    }
                }).then((dataUrl) => {
                    saveDataUrl(dataUrl, 'leaflet_map.png');
                }).catch((error) => {
                    console.error('Saving the Leaflet map failed', error);
                    alert('Could not save the map. Please check the browser console for details.');
                }).finally(() => {
                    // restore previous colobar styles
                    preservedStyles.forEach(item => {
                        if (item.style === null) {
                            item.element.removeAttribute('style');
                        } else {
                            item.element.setAttribute('style', item.style);
                        }
                    });

                    // 
                    restoreMapControlsAfterExport(hiddenElements);
                    map.invalidateSize(false);
                });
            });
        });
}


function getLeafletDownloadArea(map = MAP_BE) {
    const bounds = map.getBounds();

    const area = {
        minLon: bounds.getWest(),
        maxLon: bounds.getEast(),
        minLat: bounds.getSouth(),
        maxLat: bounds.getNorth(),
        polygons: []
    };

    // selected region
    const country = $('#select-country-region').val();
    if (country === 'region') {
        const region = $('#select-region-name').val();
        if (!region) {
            return false;
        }
        area.polygons.push({
            subdivision: LAYERS.subdivision_clip[map.maproom],
            field: region
        });
    }

    // selected polygon
    const sp_avg = $('#support-spatial-average').val();
    const selected = $('.selected-subdiv-poly').val();

    if (sp_avg && sp_avg !== 'gridpoint' && selected) {
        const poly = getClickPolygon();
        if (poly === null) {
            return false;
        }
        area.polygons.push({
            subdivision: sp_avg,
            field: poly
        });
    }

    return area;
}


function downloadLeafletData(map = MAP_BE) {
    const download = $('#map-control-download-data');

    if (download.length === 0) {
        return;
    }

    $('.leaflet-download-data')
        .off('click.downLeafletData')
        .on('click.downLeafletData', function() {
            if (!map.downloadQuery || !map.downloadEndpoint) {
                return;
            }

            if (!map.rasterImage || !map.hasLayer(map.rasterImage)) {
                return;
            }

            if ($('#raster-image-opacity-slide').val() === '0') {
                return;
            }

            const format = $(this).data('format');
            const area = getLeafletDownloadArea(map);

            if (!area || map.downloadRequest) {
                return;
            }

            bootstrap.Dropdown.getOrCreateInstance(
                download.get(0)
            ).hide();

            const endpoint = new URL(
                map.downloadEndpoint,
                window.location.href
            );

            endpoint.searchParams.set('download', format);
            endpoint.searchParams.set('area', JSON.stringify(area));

            map.downloadRequest = $.ajax({
                type: 'POST',
                url: endpoint.href,
                data: map.downloadQuery,
                contentType: 'application/json',
                xhrFields: {
                    responseType: 'blob'
                },
                beforeSend: () => {
                    download.prop('disabled', true);
                    map.spin(true, spinnerMapOptions());
                },
                success: (data, status, xhr) => {
                    const disposition = xhr.getResponseHeader(
                        'Content-Disposition'
                    );

                    if (!disposition || !disposition.includes('attachment')) {
                        return;
                    }

                    const url = URL.createObjectURL(data);
                    const link = document.createElement('a');
                    link.download = `leaflet_map.${format}`;
                    link.href = url;
                    document.body.appendChild(link);
                    link.click();
                    document.body.removeChild(link);

                    setTimeout(() => {
                        URL.revokeObjectURL(url);
                    }, 1000);
                }
            }).always(() => {
                map.spin(false);
                map.downloadRequest = null;
                download.prop('disabled', !map.downloadQuery);
            });
        });
}

