$(document).ready(async function() {
    $('[data-bs-toggle="tooltip"]').tooltip();
    const temporalResolution = 'monthly';
    const map = createLeafletTileLayer('div-map-container', MTO_INIT);

    $('#div-map-time-navigation')
        .removeClass('d-flex')
        .addClass('d-none');

    await setOffCanvasSeasFcstMapControl(temporalResolution);

    for (const chart of ['ter', 'cdf', 'pdf']) {
        $(`.${temporalResolution}-${chart}-select2`).select2({
            minimumResultsForSearch: -1,
            dropdownParent: $(`#${temporalResolution}-${chart}-control`)
        });
        $(`#btn-div-chart-${chart}`).on('click', async () => {
            await setAnalysisExpandModalSeasFcst(
                temporalResolution, `div-chart-${chart}`, chart
            );
        });
    }

    const mapOptions = {};
    displayClimateSeasFcstMap(temporalResolution, mapOptions, map);

    $('#map-control-offcanvas-dataselect').on(
        'hidden.bs.offcanvas',
        () => displayClimateSeasFcstMap(
            temporalResolution, mapOptions, map
        )
    );
    $('#map-control-redraw').on(
        'click',
        () => displayClimateSeasFcstMap(
            temporalResolution, mapOptions, map
        )
    );

    mapClickLayersSpatialAverage(
        preview_seasfcst_display_charts,
        temporalResolution,
        map
    );
    $('#support-spatial-average').prop('disabled', true);
    $('#list-spatial-average').prop('disabled', true);
});
