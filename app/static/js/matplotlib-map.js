$(document).ready(function() {
    if ($('#modal-map-matplotlib').length === 0) {
        return;
    }

    const container = 'modal-body-div-map';

    let preview = null;
    let timer;
    let request = 0;

    // show modal
    $('#map-control-matplotlib').on('click', () => {
        showModalDialog('modal-map-matplotlib');
    });

    // font family
    PLOTLY_TITLE_FONTS.forEach(font => {
        $('#matplotlib-font').append(
            $('<option>', {
                value: font.value,
                text: font.label
            })
        );
    });

    // initialize map
    $('#modal-map-matplotlib').on('shown.bs.modal', () => {
        setMatplotlibMapControl();
        updatePreview();
    });

    // update map
    $('#matplotlib-replot').on('click', () => {
        updatePreview();
    });

    // download map
    $('#matplotlib-download').on('click', async () => {
        if (!preview) {
            return;
        }

        const current = preview;
        const id = ++request;

        current.saving = true;

        $('#matplotlib-download').prop('disabled', true);

        try {
            const png = await domtoimage.toPng(current.page, {
                bgcolor: '#ffffff',
                width: current.width,
                height: current.height,
                scale: 2,
                style: {
                    transform: 'none',
                    position: 'relative',
                    top: '0px',
                    left: '0px'
                }
            });

            if (id !== request || preview !== current) {
                return;
            }

            const link = document.createElement('a');

            link.href = png;
            link.download = 'this_image.png';

            document.body.appendChild(link);

            link.click();

            document.body.removeChild(link);

        } catch (error) {
            if (preview === current) {
                flashMessage('Unable to download the map.', 'error');
                console.error(error);
            }
        } finally {
            current.saving = false;

            if (preview === current) {
                updateDownload();
            }
        }
    });

    // zoom
    $('#matplotlib-zoom').on('input', function() {
        const zoom = Number(this.value);

        $('#matplotlib-zoom-value').text(`${Math.round(zoom)}%`);

        if (preview) {
            preview.view.setZoom(
                preview.baseZoom + Math.log2(zoom / 100),
                { animate: false }
            );
        }
    });

    // frame dimensions
    ['width', 'height'].forEach(key => {
        $(`#matplotlib-${key}`).on('input', function() {
            $(`#matplotlib-${key}-value`).text(`${this.value}%`);

            clearTimeout(timer);

            timer = setTimeout(() => {
                updatePreview();
            }, 250);
        });
    });

    // background
    $('#matplotlib-show-background').on('change', function() {
        $('#matplotlib-background-control')
            .toggle($(this).is(':checked'));
    });

    // raster opacity
    $('#matplotlib-opacity').on('input', function() {
        $('#matplotlib-opacity-value').text(this.value);

        if (preview) {
            request++;

            preview.view.rasterImage.setOpacity(
                Number(this.value)
            );
        }
    });

    // map settings
    $('#matplotlib-control').on('input change', 'input, select', function() {
        if (!preview) {
            return;
        }

        if (['matplotlib-zoom', 'matplotlib-opacity'].includes(this.id)) {
            return;
        }

        request++;

        preview.modified = true;

        $('#matplotlib-download').prop('disabled', true);
    });

    // close modal
    $('#modal-map-matplotlib').on('hidden.bs.modal', () => {
        clearPreview();
    });

    // remove preview
    function clearPreview() {
        request++;

        clearTimeout(timer);

        if (preview) {
            const current = preview;

            preview = null;

            current.observer.disconnect();
            current.view.remove();
        }

        $(`#${container}`).empty();

        $('#matplotlib-download').prop('disabled', true);
    }

    // download availability
    function updateDownload() {
        if (!preview) {
            return;
        }

        const image = preview.view.rasterImage.getElement();

        const loading = preview.background &&
            preview.background.isLoading();

        const disabled = preview.modified ||
            preview.moving ||
            preview.saving ||
            preview.failed ||
            preview.loadingLogo ||
            loading ||
            !image.complete ||
            !image.naturalWidth;

        $('#matplotlib-download').prop('disabled', Boolean(disabled));
    }

    // update preview
    function updatePreview() {
        const map = MAP_BE;

        if (!map.rasterImage || !map.rasterImage.mapData) {
            flashMessage('Please wait until the map is displayed.', 'warning');
            return;
        }

        const center = preview
            ? preview.view.getCenter()
            : map.getCenter();

        clearPreview();

        const query = getMatplotlibMapControl();

        // raster colorbar
        if (query.colorbar && map.colorBar) {
            const colorbar = $(map.colorBar.getContainer());
            const image = colorbar.find('.raster-colorbar-image').get(0);

            if (image && !image.complete) {
                const id = request;

                $(image).one('load error', () => {
                    if (id === request) {
                        updatePreview();
                    }
                });
                return;
            }

            if (image && !image.naturalWidth) {
                flashMessage('Unable to load the colorbar.', 'error');
                return;
            }

            query.colorbarImage = image;
        }

        try {
            const current = createMatplotlibView(
                container, query, center, map
            );

            preview = current;

            const view = current.view;

            // zoom or move map
            view.on('movestart', () => {
                if (preview !== current) {
                    return;
                }

                request++;

                current.moving = true;

                updateDownload();
            });

            view.on('moveend', () => {
                if (preview !== current) {
                    return;
                }

                const zoom = 100 * Math.pow(
                    2, view.getZoom() - current.baseZoom
                );

                $('#matplotlib-zoom').val(zoom);
                $('#matplotlib-zoom-value')
                    .text(`${Math.round(zoom)}%`);

                current.moving = false;

                drawMatplotlibMap(current, map);

                updateDownload();
            });

            // reset map center
            view.on('dblclick', () => {
                view.panTo(map.getCenter());
            });

            // raster image
            view.rasterImage.on('load', () => {
                if (preview === current) {
                    updateDownload();
                }
            });

            view.rasterImage.on('error', () => {
                if (preview === current) {
                    current.failed = true;

                    flashMessage('Unable to load the map.', 'error');

                    updateDownload();
                }
            });

            // background map
            if (current.background) {
                current.background.on('loading', () => {
                    if (preview === current) {
                        current.failed = false;
                        updateDownload();
                    }
                });

                current.background.on('load', () => {
                    if (preview === current) {
                        updateDownload();
                    }
                });

                current.background.on('tileerror', () => {
                    if (preview === current && !current.failed) {
                        current.failed = true;

                        flashMessage(
                            'Unable to load the background map.',
                            'error'
                        );

                        updateDownload();
                    }
                });

                current.background.addTo(view);
            }

            // logo
            if (query.logo) {
                current.loadingLogo = true;

                loadPlotlyExportLogo().then(logo => {
                    if (preview !== current) {
                        return;
                    }

                    current.logo = logo;
                    current.loadingLogo = false;

                    drawMatplotlibMap(current, map);

                    updateDownload();
                });
            }

            drawMatplotlibMap(current, map);

            updateDownload();

        } catch (error) {
            clearPreview();

            flashMessage('Unable to create the map.', 'error');

            console.error(error);
        }
    }
});


function setMatplotlibMapControl(map = MAP_BE) {
    const title = $('#colorbar-title-user').val();

    const date = $(map.displayText_date.getContainer()).text();

    $('#matplotlib-title').val(title);
    $('#matplotlib-subtitle').val(date);
    $('#matplotlib-colorbar-title').val(title);

    $('#matplotlib-source').val(MTO_INIT.metServiceName);

    ['zoom', 'width', 'height'].forEach(key => {
        $(`#matplotlib-${key}`).val(100);
        $(`#matplotlib-${key}-value`).text('100%');
    });

    const opacity = $('#raster-image-opacity-slide').val();

    $('#matplotlib-opacity').val(opacity);
    $('#matplotlib-opacity-value').text(opacity);

    $('#matplotlib-basemap-style').val($('#map-basemap-style').val());

    $('#matplotlib-show-background')
        .prop('checked', false)
        .trigger('change');
}


function getMatplotlibMapControl() {
    let query = new Object();

    query.showTitle = $('#matplotlib-show-title').is(':checked');
    query.title = $('#matplotlib-title').val();
    query.titleSize = Number($('#matplotlib-title-size').val());
    query.titleColor = $('#matplotlib-title-color').val();
    query.font = $('#matplotlib-font').val() || 'Arial, sans-serif';

    query.showSubtitle = $('#matplotlib-show-subtitle').is(':checked');
    query.subtitle = $('#matplotlib-subtitle').val();

    query.zoom = Number($('#matplotlib-zoom').val()) / 100;
    query.width = Number($('#matplotlib-width').val()) / 100;
    query.height = Number($('#matplotlib-height').val()) / 100;

    query.background = $('#matplotlib-show-background').is(':checked');
    query.basemap = $('#matplotlib-basemap-style').val();
    query.opacity = Number($('#matplotlib-opacity').val());

    query.frame = $('#matplotlib-show-frame').is(':checked');
    query.boundaries = $('#matplotlib-show-boundaries').is(':checked');

    query.grid = $('#matplotlib-show-grid').is(':checked');
    query.gridColor = $('#matplotlib-grid-color').val();
    query.coordinates = $('#matplotlib-show-coordinates').is(':checked');

    query.colorbar = $('#matplotlib-show-colorbar').is(':checked');
    query.colorbarTitle = $('#matplotlib-colorbar-title').val();
    query.colorbarSize = Number($('#matplotlib-colorbar-size').val());
    query.colorbarColor = $('#matplotlib-colorbar-color').val();
    query.colorbarLength = Number($('#matplotlib-colorbar-length').val()) / 100;
    query.colorbarPosition = $('#matplotlib-colorbar-position').val();
    query.colorbarBox = $('#matplotlib-colorbar-box').is(':checked');

    query.logo = $('#matplotlib-show-logo').is(':checked');

    query.showSource = $('#matplotlib-show-source').is(':checked');
    query.source = $('#matplotlib-source').val();

    return query;
}


function createMatplotlibView(container, query, center, map = MAP_BE) {
    const size = map.getSize();

    const widthMap = Math.max(250, Math.round(size.x * query.width));
    const heightMap = Math.max(200, Math.round(size.y * query.height));

    const left = query.coordinates ? 65 : 12;
    const right = query.coordinates ? 35 : 12;

    const header = query.showTitle || query.showSubtitle || query.logo
        ? 70 : 10;

    const top = header + (query.coordinates ? 28 : 5);
    const bottom = query.showSource ? 45 : 12;

    const width = left + widthMap + right;
    const height = top + heightMap + bottom;

    const divCont = $(`#${container}`);

    // map page
    const page = $('<div>')
        .addClass('matplotlib-page')
        .css({
            width: `${width}px`,
            height: `${height}px`
        })
        .appendTo(divCont);

    // leaflet map
    const divMap = $('<div>')
        .addClass('matplotlib-view')
        .css({
            left: `${left}px`,
            top: `${top}px`,
            width: `${widthMap}px`,
            height: `${heightMap}px`
        })
        .appendTo(page);

    const baseZoom = map.getZoom();

    const view = L.map(divMap[0], {
        center: center,
        zoom: baseZoom + Math.log2(query.zoom),
        minZoom: baseZoom - 1,
        maxZoom: baseZoom + Math.log2(3),
        zoomSnap: 0,
        zoomControl: false,
        attributionControl: false,
        doubleClickZoom: false,
        scrollWheelZoom: true,
        dragging: true,
        zoomAnimation: true,
        fadeAnimation: false,
        trackResize: false
    });

    let background = null;
    let observer;

    try {
        // background map
        if (query.background) {
            background = selectLeafletBasemapStyle(
                query.basemap, MTO_INIT
            );

            if (!background) {
                throw new Error('Background map unavailable.');
            }
        }

        // climate raster
        const data = map.rasterImage.mapData;

        const options = {
            type: 'image',
            opacity: query.opacity,
            fitbounds: false
        };

        leafletRasterImage(
            data.png, data.bounds, options, view
        );

        // administrative boundaries
        if (query.boundaries) {
            drawMatplotlibBoundaries(view, map);
        }

        // map appearance
        const canvas = $('<canvas>')
            .addClass('matplotlib-decoration')
            .attr({
                width: width * 2,
                height: height * 2
            })
            .css({
                width: `${width}px`,
                height: `${height}px`
            })
            .appendTo(page);

        // adjust preview size
        function resizePreview() {
            const scale = Math.min(
                (divCont[0].clientWidth - 10) / width,
                (divCont[0].clientHeight - 10) / height,
                1
            );

            page.css(
                'transform',
                `translate(-50%, -50%) scale(${scale})`
            );
        }

        observer = new ResizeObserver(resizePreview);

        observer.observe(divCont[0]);

        resizePreview();

        return {
            view: view,
            page: page[0],
            canvas: canvas[0],
            query: query,
            background: background,
            observer: observer,
            baseZoom: baseZoom,
            width: width,
            height: height,
            left: left,
            top: top,
            logo: null,
            modified: false,
            moving: false,
            saving: false,
            failed: false,
            loadingLogo: false
        };

    } catch (error) {
        if (observer) {
            observer.disconnect();
        }

        view.remove();
        page.remove();

        throw error;
    }
}


function drawMatplotlibBoundaries(view, map = MAP_BE) {
    const selected = $('#map-display-subdivision').val() || [];

    selected.forEach(key => {
        const layer = map.subdivisions[key];

        if (!layer || !map.hasLayer(layer)) {
            return;
        }

        layer.eachLayer(item => {
            if (!item.getLatLngs) {
                return;
            }

            const options = {
                color: item.options.color,
                weight: item.options.weight,
                opacity: item.options.opacity,
                fill: false,
                interactive: false
            };

            if (item instanceof L.Polygon) {
                L.polygon(item.getLatLngs(), options).addTo(view);
            } else {
                L.polyline(item.getLatLngs(), options).addTo(view);
            }
        });
    });
}


function drawMatplotlibMap(preview, map = MAP_BE) {
    const query = preview.query;
    const view = preview.view;

    const width = preview.width;
    const height = preview.height;

    const left = preview.left;
    const top = preview.top;

    const size = view.getSize();

    const ctx = preview.canvas.getContext('2d');

    ctx.setTransform(2, 0, 0, 2, 0, 0);

    ctx.clearRect(0, 0, width, height);

    // title
    if (query.showTitle) {
        ctx.fillStyle = query.titleColor;
        ctx.font = `bold ${query.titleSize}px ${query.font}`;
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';

        ctx.fillText(
            query.title,
            width / 2,
            28,
            Math.max(100, width - 140)
        );
    }

    // subtitle
    if (query.showSubtitle) {
        ctx.fillStyle = '#000000';
        ctx.font = `13px ${query.font}`;
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';

        ctx.fillText(
            query.subtitle,
            width / 2,
            52,
            Math.max(100, width - 140)
        );
    }

    // map position
    ctx.save();

    ctx.translate(left, top);

    // grid and coordinates
    if (query.grid || query.coordinates) {
        drawMatplotlibGrid(ctx, query, view);
    }

    // legend inside the map
    if (query.colorbar && map.colorBar) {
        drawMatplotlibColorbar(
            ctx, query, size.x, size.y, map
        );
    }

    // map frame
    if (query.frame) {
        ctx.strokeStyle = '#000000';
        ctx.lineWidth = 1.5;

        ctx.setLineDash([]);

        ctx.strokeRect(0, 0, size.x, size.y);
    }

    ctx.restore();

    // logo
    if (query.logo && preview.logo) {
        const logo = preview.logo;

        const h = 50;
        const w = h * logo.naturalWidth / logo.naturalHeight;

        ctx.drawImage(logo, 10, 10, w, h);
    }

    // source
    if (query.showSource) {
        ctx.fillStyle = '#000000';
        ctx.font = `11px ${query.font}`;
        ctx.textAlign = 'left';
        ctx.textBaseline = 'middle';

        ctx.fillText(
            query.source,
            left,
            height - 22,
            size.x
        );
    }
}


function drawMatplotlibGrid(ctx, query, map) {
    const bounds = map.getBounds();
    const size = map.getSize();

    const west = bounds.getWest();
    const east = bounds.getEast();

    const south = bounds.getSouth();
    const north = bounds.getNorth();

    const intervals = [
        0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 20, 30, 60
    ];

    const range = Math.max(east - west, north - south);
    const step = intervals.find(x => x >= range / 6) || 60;

    ctx.save();

    ctx.strokeStyle = query.gridColor;
    ctx.fillStyle = '#333333';

    ctx.lineWidth = 0.5;
    ctx.font = `12px ${query.font}`;

    ctx.setLineDash([4, 4]);

    // longitude
    for (let x = Math.ceil(west / step) * step; x <= east; x += step) {
        const point = map.latLngToContainerPoint([south, x]);

        if (query.grid) {
            ctx.beginPath();

            ctx.moveTo(point.x, 0);
            ctx.lineTo(point.x, size.y);

            ctx.stroke();
        }

        if (query.coordinates) {
            const label = `${Number(Math.abs(x).toFixed(2))}°${x < 0 ? 'W' : 'E'}`;

            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';

            ctx.fillText(label, point.x, -12);
        }
    }

    // latitude
    for (let y = Math.ceil(south / step) * step; y <= north; y += step) {
        const point = map.latLngToContainerPoint([y, west]);

        if (query.grid) {
            ctx.beginPath();

            ctx.moveTo(0, point.y);
            ctx.lineTo(size.x, point.y);

            ctx.stroke();
        }

        if (query.coordinates) {
            const label = `${Number(Math.abs(y).toFixed(2))}°${y < 0 ? 'S' : 'N'}`;

            ctx.textAlign = 'right';
            ctx.textBaseline = 'middle';

            ctx.fillText(label, -8, point.y);
        }
    }

    ctx.restore();
}


function drawMatplotlibColorbar(ctx, query, width, height, map = MAP_BE) {
    const colorbar = $(map.colorBar.getContainer());

    const colors = colorbar.find('.ckeyh-color td');
    const labels = colorbar.find('.ckeyh-label td');
    const image = query.colorbarImage;

    if (!image && colors.length < 2) {
        return;
    }

    // categorical colorbar
    const categorical = labels.children('div').length > 0;
    const ranges = labels.children('div:nth-child(2)').text().trim();

    const lineHeight = Math.max(15, query.colorbarSize + 3);

    let length = (width - 50) * query.colorbarLength;
    let legendHeight = 15 + lineHeight;

    if (categorical && ranges) {
        legendHeight += lineHeight;
    }

    // raster colorbar
    if (image) {
        const ratio = image.naturalHeight / image.naturalWidth;

        length = Math.min(length, (height - 75) / ratio);
        legendHeight = length * ratio;
    }

    const y = height - legendHeight - 35;

    let start = (width - length) / 2;

    if (query.colorbarPosition === 'bottom_left') {
        start = 25;
    }

    if (query.colorbarPosition === 'bottom_right') {
        start = width - length - 25;
    }

    ctx.save();

    // legend background
    if (query.colorbarBox) {
        const top = query.colorbarTitle ? y - 30 : y;

        ctx.fillStyle = 'rgba(255, 255, 255, 0.88)';

        ctx.fillRect(
            start - 14,
            top,
            length + 28,
            height - top - 13
        );

        ctx.strokeStyle = '#808080';
        ctx.lineWidth = 0.5;

        ctx.strokeRect(
            start - 14,
            top,
            length + 28,
            height - top - 13
        );
    }

    // legend title
    ctx.textAlign = 'center';
    ctx.textBaseline = 'alphabetic';
    ctx.fillStyle = query.colorbarColor;

    ctx.font = `${query.colorbarSize + 2}px ${query.font}`;

    ctx.fillText(
        query.colorbarTitle,
        start + length / 2,
        y,
        length
    );

    // raster colorbar
    if (image) {
        ctx.drawImage(
            image,
            start,
            y + 8,
            length,
            legendHeight
        );

        ctx.restore();
        return;
    }

    const step = categorical
        ? length / colors.length
        : length / (colors.length - 1);

    let x = start;

    // colors
    colors.each(function(i) {
        let w = step;

        if (!categorical && (i === 0 || i === colors.length - 1)) {
            w = step / 2;
        }

        ctx.fillStyle = $(this).css('background-color');

        ctx.fillRect(x, y + 8, w, 15);

        x += w;
    });

    ctx.strokeStyle = '#000000';
    ctx.lineWidth = 0.5;

    ctx.strokeRect(start, y + 8, length, 15);

    // labels
    ctx.fillStyle = query.colorbarColor;
    ctx.font = `${query.colorbarSize}px ${query.font}`;

    labels.each(function(i) {
        const x = start + step * (i + 0.5);

        if (categorical) {
            const label = $(this).children('div');

            ctx.fillText(
                label.eq(0).text(),
                x,
                y + 23 + lineHeight,
                step - 2
            );

            if (ranges) {
                ctx.fillText(
                    label.eq(1).text(),
                    x,
                    y + 23 + 2 * lineHeight,
                    step - 2
                );
            }
        } else {
            ctx.fillText($(this).text(), x, y + 23 + lineHeight);
        }
    });

    ctx.restore();
}