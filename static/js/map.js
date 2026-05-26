let map;
let currentMarker;
let currentCircle;
let currentData = {};
let seoulGeoJSON = null;  // 서울 윤곽 폴리곤 (커버리지 판별용)
let guideMarker = null;   // 초기 가이드 핀
let hintShown = false;    // 첫 클릭 안내 말풍선 1회 표시 여부

// GTX-A 역 정보
const GTX_A_STATIONS = [
    { name: "동탄",  lat: 37.2001, lng: 127.0866 },
    { name: "지제",  lat: 37.1107, lng: 127.0742 },
    { name: "구성",  lat: 37.2747, lng: 127.1162 },
    { name: "수원",  lat: 37.2663, lng: 127.0009 },
    { name: "성남",  lat: 37.4386, lng: 127.1378 },
    { name: "판교",  lat: 37.3952, lng: 127.1108 },
    { name: "양재",  lat: 37.4847, lng: 127.0344 },
    { name: "삼성",  lat: 37.5088, lng: 127.0629 },
    { name: "수서",  lat: 37.4872, lng: 127.1006 },
];

function initMap() {
    map = L.map("map").setView([37.35, 127.05], 10);
    L.tileLayer("https://tiles.stadiamaps.com/tiles/alidade_smooth_dark/{z}/{x}/{y}{r}.png", {
        attribution: "© Stadia Maps © OpenStreetMap"
    }).addTo(map);
    map.on("click", onMapClick);

    document.querySelectorAll('.tab-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
            btn.classList.add('active');
            const tab = btn.dataset.tab;
            document.getElementById('tab-location').classList.toggle('hidden', tab !== 'location');
            document.getElementById('tab-investment').classList.toggle('hidden', tab !== 'investment');
        });
    });

    const sidebar = document.getElementById('sidebar');
    const mapToggle = document.getElementById('map-toggle');

    document.getElementById('sidebar-toggle').onclick = () => {
        sidebar.classList.remove('open');
        mapToggle.classList.add('visible');
    };
    mapToggle.onclick = () => {
        sidebar.classList.add('open');
        mapToggle.classList.remove('visible');
    };

    document.getElementById('score-breakdown-toggle').onclick = () => {
        const el = document.getElementById('score-breakdown');
        const btn = document.getElementById('score-breakdown-toggle');
        const isHidden = el.classList.contains('hidden');
        el.classList.toggle('hidden');
        btn.textContent = isHidden ? '▲ 점수 산정 근거 닫기' : '▼ 점수 산정 근거 보기';
    };

    // 서울 윤곽 폴리곤 로딩 (커버리지 판별 + 다크 마스크)
    fetch('/static/data/seoul_outline.geojson')
        .then(r => r.json())
        .then(data => {
            seoulGeoJSON = data;
            _addDarkMask(data);
        });

    // 서울 구 경계 (참고용 시각 레이어)
    fetch('/static/data/seoul_gu.geojson')
        .then(r => r.json())
        .then(data => {
            // 구 경계선
            L.geoJSON(data, {
                style: {
                    color: '#00BCD4',
                    weight: 1.5,
                    fillOpacity: 0,
                    opacity: 0.5
                }
            }).addTo(map);

            // 구 이름 라벨
            data.features.forEach(feature => {
                const layer = L.geoJSON(feature);
                const center = layer.getBounds().getCenter();
                const name = feature.properties.name || feature.properties.SIG_KOR_NM || '';
                if (name) {
                    L.marker(center, {
                        icon: L.divIcon({ className: 'gu-label', html: name, iconSize: null }),
                        interactive: false
                    }).addTo(map);
                }
            });
        });

    _addGtxALayer();
    _addCoverageLayer();
    _addGuidePin();
}

// 경기도 GTX-A 역 (서울역 제외 — 서울은 전역 허용이므로 원형 불필요)
const GYEONGGI_GTX_NAMES = new Set(['동탄', '지제', '구성', '수원', '성남', '판교']);

function _addDarkMask(seoulData) {
    // 세계 전체를 덮는 외곽 링
    const worldRing = [[-180,-90],[180,-90],[180,90],[-180,90],[-180,-90]];

    // 서울 각 자치구 폴리곤을 구멍으로 (FeatureCollection of Polygon)
    const seoulHoles = [];
    seoulData.features.forEach(f => {
        const geom = f.geometry;
        if (geom.type === 'Polygon') {
            seoulHoles.push(geom.coordinates[0]);
        } else if (geom.type === 'MultiPolygon') {
            geom.coordinates.forEach(poly => seoulHoles.push(poly[0]));
        }
    });

    // 경기도 GTX-A 6역 반경 2km 원형을 구멍으로
    const circleHoles = GTX_A_STATIONS
        .filter(st => GYEONGGI_GTX_NAMES.has(st.name))
        .map(st => {
            const circle = turf.circle([st.lng, st.lat], 2, { units: 'kilometers', steps: 64 });
            return circle.geometry.coordinates[0];
        });

    const maskFeature = {
        type: 'Feature',
        geometry: {
            type: 'Polygon',
            coordinates: [worldRing, ...seoulHoles, ...circleHoles]
        }
    };

    // 마스크 전용 pane — 벡터 레이어(400)보다 낮게 설정해 커버리지 원형 위에 렌더
    map.createPane('darkMaskPane');
    map.getPane('darkMaskPane').style.zIndex = '390';
    map.getPane('darkMaskPane').style.pointerEvents = 'none';

    L.geoJSON(maskFeature, {
        pane: 'darkMaskPane',
        style: {
            color: 'none',
            fillColor: '#000',
            fillOpacity: 0.3,
            stroke: false,
        }
    }).addTo(map);
}

function _addCoverageLayer() {
    // 경기도 역 6개만 반경 2km 커버리지 원형 표시
    GTX_A_STATIONS
        .filter(st => GYEONGGI_GTX_NAMES.has(st.name))
        .forEach(st => {
            L.circle([st.lat, st.lng], {
                radius: 2000,
                color: '#FF6D00',
                weight: 1,
                opacity: 0.4,
                fillColor: '#FF6D00',
                fillOpacity: 0.07,
                interactive: false,
            }).addTo(map);
        });
}

function _addGtxALayer() {
    // GTX-A 노선 라인 (역 좌표 순서대로)
    const lineCoords = GTX_A_STATIONS.map(s => [s.lat, s.lng]);
    L.polyline(lineCoords, {
        color: '#FF6D00',
        weight: 3.5,
        opacity: 0.85,
        dashArray: null,
    }).addTo(map).bindTooltip("GTX-A", { permanent: false, direction: "top" });

    // GTX-A 역 마커
    const stationIcon = L.divIcon({
        className: 'gtx-station-icon',
        html: '<div class="gtx-dot"></div>',
        iconSize: [14, 14],
        iconAnchor: [7, 7],
    });

    GTX_A_STATIONS.forEach(st => {
        L.marker([st.lat, st.lng], { icon: stationIcon, interactive: true })
            .addTo(map)
            .bindTooltip(`GTX-A ${st.name}역`, { direction: "top", className: "gtx-tooltip" });
    });
}

function _addGuidePin() {
    const icon = L.divIcon({
        className: '',
        html: `<div style="position:relative;width:180px;height:26px;pointer-events:none;">
            <div class="guide-pin-dot" style="position:absolute;top:6px;left:0;"></div>
            <div class="guide-bubble" style="position:absolute;top:0;left:22px;">여기를 클릭해보세요 →</div>
        </div>`,
        iconSize: [180, 26],
        iconAnchor: [7, 13],
    });
    guideMarker = L.marker([37.4386, 127.1378], { icon, interactive: false, zIndexOffset: 1000 })
        .addTo(map);
}

// 사이드바 열기/닫기
function openSidebar() {
    document.getElementById('sidebar').classList.add('open');
    document.getElementById('map-toggle').classList.remove('visible');
}
function closeSidebar() {
    document.getElementById('sidebar').classList.remove('open');
    document.getElementById('map-toggle').classList.add('visible');
}

// 용도지역 → 개발가능성 점수
function _zoneScore(zoneName) {
    if (!zoneName || zoneName === '정보 없음' || zoneName === '미지정' || zoneName === '없음') {
        return { score: 8, reason: '데이터 없음 — 기본값 적용' };
    }
    // 구체적인 키워드를 앞에 배치해 오매칭 방지
    const table = [
        { kw: '중심상업',      score: 20, reason: '용적률 최고·허용 용도 최다' },
        { kw: '일반상업',      score: 18, reason: '고용적률, 다양한 용도 허용' },
        { kw: '근린상업',      score: 17, reason: '중고층 상업 허용' },
        { kw: '유통상업',      score: 16, reason: '대형 유통·물류 특화' },
        { kw: '준주거',        score: 16, reason: '주거+상업 복합 가능' },
        { kw: '준공업',        score: 14, reason: '제조+주거·상업 혼용 가능' },
        { kw: '일반공업',      score: 13, reason: '다양한 공업 허용' },
        { kw: '전용공업',      score: 12, reason: '공업 외 용도 제한' },
        { kw: '제3종일반주거', score: 12, reason: '고층 주거, 상업 제한' },
        { kw: '제2종일반주거', score: 10, reason: '중층 주거 위주' },
        { kw: '제1종일반주거', score:  7, reason: '저층 주거 전용, 용적률 낮음' },
        { kw: '제2종전용주거', score:  6, reason: '저밀도 전용주거, 용도 제한' },
        { kw: '제1종전용주거', score:  5, reason: '최저밀도 전용주거, 개발 여지 최소' },
        { kw: '자연녹지',      score:  4, reason: '원칙적 개발 불가, 조건부 허용' },
        { kw: '생산녹지',      score:  3, reason: '농업 목적 유지, 개발 제한' },
        { kw: '보전녹지',      score:  2, reason: '개발 엄격 제한' },
        { kw: '개발제한',      score:  2, reason: '그린벨트 — 개발 원칙 불가' },
    ];
    for (const { kw, score, reason } of table) {
        if (zoneName.includes(kw)) return { score, reason };
    }
    return { score: 8, reason: '기타 용도지역 — 기본값 적용' };
}

// 점수 계산
function calcScore(infraData, landpriceData, landuseData, investData) {
    const subway   = infraData?.subway   ?? { nearest: [], count: 0, lines_1km: 0 };
    const schools  = infraData?.schools  ?? { count: 0, count_500m: 0 };
    const parks    = infraData?.parks    ?? { count: 0, count_500m: 0 };
    const hospitals = infraData?.hospitals ?? { count: 0, count_500m: 0, type_breakdown: {} };

    // ── 1. GTX/교통 접근성 (25점) ──
    const nearest     = subway.nearest?.[0];
    const nearestDist = nearest?.distance ?? 9999;
    const nearestName = nearest?.name ?? '없음';
    const linesCount  = subway.lines_1km ?? 0;

    const transitBase = nearestDist <= 500  ? 15
        : nearestDist <= 1000 ? 12
        : nearestDist <= 1500 ? 8
        : nearestDist <= 2000 ? 5 : 2;
    const lineBonus = Math.min(linesCount * 3, 6);

    let gtxBonus = 0, minGtxDist = 9999;
    if (window._clickLat && window._clickLng) {
        try {
            const clickPt = turf.point([window._clickLng, window._clickLat]);
            const dists = GTX_A_STATIONS.map(st =>
                turf.distance(clickPt, turf.point([st.lng, st.lat])) * 1000
            );
            minGtxDist = Math.min(...dists);
            gtxBonus = minGtxDist <= 1000 ? 4 : 0;
        } catch (_) {}
    }
    const transit = Math.min(transitBase + lineBonus + gtxBonus, 25);

    // ── 2. 개발 가능성 (20점) ──
    const zoneName = landuseData?.zone_name ?? '';
    const { score: dev, reason: devReason } = _zoneScore(zoneName);

    // ── 3. 노후도 (20점) ──
    const agingData    = infraData?.aging;
    const avgBuildYear = agingData?.avg_build_year ?? null;
    const ageYears     = agingData?.age ?? null;
    const aging        = agingData?.score ?? 10;
    const agingFallbackCity = agingData?.fallback_city ?? null;

    // ── 4. 생활인프라 (15점) ──
    const pc = parks.count_500m ?? 0;
    const parkScore = pc >= 3 ? 5 : pc === 2 ? 4 : pc === 1 ? 2 : 0;

    const tb = hospitals.type_breakdown ?? {};
    const hasMajor   = (tb.major?.length   ?? 0) > 0;
    const hasGeneral = (tb.general?.length  ?? 0) >= 2;
    const hospScore  = Math.min((hasMajor ? 3 : 0) + (hasGeneral ? 2 : 0), 5);

    const sc = schools.count_500m ?? 0;
    const schoolScore = sc >= 3 ? 5 : sc === 2 ? 4 : sc === 1 ? 2 : 0;

    const life = Math.min(parkScore + hospScore + schoolScore, 15);

    // ── 5. 수익성 (20점) ──
    const rankPct  = investData?.land_trade?.rank_pct  ?? null;
    const guTotal  = investData?.land_trade?.gu_total  ?? 0;
    let profit = 10;
    if (rankPct !== null) {
        profit = rankPct <= 0.10 ? 20
            : rankPct <= 0.25 ? 16
            : rankPct <= 0.50 ? 12
            : rankPct <= 0.75 ? 8 : 4;
    }

    return {
        transit, dev, aging, life, profit,
        total: transit + dev + aging + life + profit,
        meta: {
            nearestDist, nearestName, linesCount, gtxBonus, minGtxDist,
            zoneName, devReason,
            avgBuildYear, ageYears, agingFallbackCity,
            parkCount: pc, hasMajor, hasGeneral,
            schoolCount: sc,
            rankPct, guTotal,
        }
    };
}

// 근거 텍스트 생성
function buildBreakdown(scores) {
    const m = scores.meta;

    function badge(score, max) {
        const r = score / max;
        return r >= 0.8 ? 'green' : r >= 0.5 ? 'yellow' : 'red';
    }

    // 1. GTX/교통 접근성
    const transitLines = [
        `최근접역: ${m.nearestName} (${m.nearestDist}m)`,
        `거리 기본점수: ${m.nearestDist <= 500 ? 15 : m.nearestDist <= 1000 ? 12 : m.nearestDist <= 1500 ? 8 : m.nearestDist <= 2000 ? 5 : 2}점`,
        `반경 1km 노선: ${m.linesCount}개 × 3점 = +${Math.min(m.linesCount * 3, 6)}점`,
    ];
    if (m.gtxBonus > 0) transitLines.push(`GTX-A 역 ${Math.round(m.minGtxDist)}m → 보너스 +4점`);
    else transitLines.push(`GTX-A 역 ${Math.round(m.minGtxDist)}m → 보너스 없음 (1km 초과)`);

    // 2. 개발 가능성
    const devLines = [
        `용도지역: ${m.zoneName || '정보 없음'}`,
        `→ ${m.devReason}`,
        '※ 개발 목적(주거/상업/업무)에 따라 적합성이 다를 수 있습니다.',
        '   실제 개발 가능 여부는 관련 기관 확인이 필요합니다.',
    ];

    // 3. 노후도
    const agingLines = [];
    if (m.avgBuildYear) {
        const yearLabel = m.agingFallbackCity
            ? `${m.avgBuildYear}년 (${m.agingFallbackCity} 평균 기준, 해당 구 데이터 준비 중)`
            : `${m.avgBuildYear}년`;
        agingLines.push(`평균 건축연도: ${yearLabel}`);
        agingLines.push(`노후 연수: 약 ${Math.round(m.ageYears)}년`);
        agingLines.push(m.ageYears >= 35 ? '→ 35년 이상 — 재개발 압력 매우 높음' :
            m.ageYears >= 25 ? '→ 25~35년 — 노후화 진행 중' :
            m.ageYears >= 15 ? '→ 15~25년 — 보통' :
            m.ageYears >= 5  ? '→ 5~15년 — 비교적 신축' :
                               '→ 5년 미만 — 신축');
    } else {
        agingLines.push('건축연도 데이터 없음 → 기본값 10점');
    }

    // 4. 생활인프라
    const lifeLines = [
        `공원 500m: ${m.parkCount}개 → ${m.parkCount >= 3 ? 5 : m.parkCount === 2 ? 4 : m.parkCount === 1 ? 2 : 0}점`,
        `종합병원: ${m.hasMajor ? '있음 +3' : '없음'} / 의원 2종+: ${m.hasGeneral ? '충족 +2' : '미충족'}`,
        `학교 500m: ${m.schoolCount}개 → ${m.schoolCount >= 3 ? 5 : m.schoolCount === 2 ? 4 : m.schoolCount === 1 ? 2 : 0}점`,
    ];

    // 5. 수익성
    const profitLines = [];
    if (m.rankPct !== null && m.guTotal > 0) {
        const topPct = Math.round(m.rankPct * 100);
        profitLines.push(`권역 내 상위 ${topPct}% (총 ${m.guTotal}개 동)`);
        profitLines.push(`권역 토지 거래 데이터 기반`);
        profitLines.push(m.rankPct <= 0.10 ? '→ 상위 10% 이내 — 고수익 기대' :
            m.rankPct <= 0.25 ? '→ 상위 25% — 양호' :
            m.rankPct <= 0.50 ? '→ 상위 50% — 보통' :
            m.rankPct <= 0.75 ? '→ 하위 50% — 미흡' : '→ 하위 25% — 저수익');
    } else {
        profitLines.push('권역 데이터 없음 → 기본값 10점');
    }

    return [
        { label: 'GTX/교통 접근성', score: scores.transit,   max: 25, color: badge(scores.transit, 25),   lines: transitLines },
        { label: '개발 가능성',     score: scores.dev,        max: 20, color: badge(scores.dev, 20),        lines: devLines },
        { label: '노후도',          score: scores.aging,      max: 20, color: badge(scores.aging, 20),      lines: agingLines },
        { label: '생활 인프라',     score: scores.life,       max: 15, color: badge(scores.life, 15),       lines: lifeLines },
        { label: '수익성',          score: scores.profit,     max: 20, color: badge(scores.profit, 20),     lines: profitLines },
    ];
}

function renderBreakdown(scores) {
    const items = buildBreakdown(scores);
    const html = items.map(item => `
        <div class="breakdown-item">
            <div class="breakdown-header">
                <span class="breakdown-label">${item.label}</span>
                <span class="breakdown-score breakdown-score-${item.color}">
                    ${item.score}/${item.max}
                </span>
            </div>
            <div class="breakdown-lines">
                ${item.lines.map(l => `<div class="breakdown-line">└ ${l}</div>`).join('')}
            </div>
        </div>
    `).join('');
    document.getElementById('breakdown-content').innerHTML = html;
}

let scoreChart = null;
function renderScoreChart(scores) {
    document.getElementById('score-section').classList.remove('hidden');
    document.getElementById('score-total-badge').textContent = `${scores.total} / 100`;

    const ctx = document.getElementById('score-chart').getContext('2d');
    if (scoreChart) scoreChart.destroy();

    scoreChart = new Chart(ctx, {
        type: 'radar',
        data: {
            labels: ['GTX/교통(25)', '개발가능성(20)', '노후도(20)', '생활인프라(15)', '수익성(20)'],
            datasets: [{
                label: '현재',
                data: [
                    scores.transit / 25 * 100,
                    scores.dev     / 20 * 100,
                    scores.aging   / 20 * 100,
                    scores.life    / 15 * 100,
                    scores.profit  / 20 * 100
                ],
                backgroundColor: 'rgba(0, 188, 212, 0.15)',
                borderColor: 'rgba(0, 188, 212, 1)',
                borderWidth: 2,
                pointBackgroundColor: 'rgba(0, 188, 212, 1)'
            }]
        },
        options: {
            scales: {
                r: {
                    min: 0, max: 100,
                    backgroundColor: 'rgba(0, 188, 212, 0.05)',
                    grid: { color: 'rgba(255,255,255,0.1)' },
                    angleLines: { color: 'rgba(255,255,255,0.1)' },
                    pointLabels: { color: '#ccc', font: { size: 11 } },
                    ticks: { display: false }
                }
            },
            plugins: {
                legend: {
                    display: false   // 시뮬레이션 데이터셋 추가 시 동적으로 on
                }
            }
        }
    });
}

// 서울 폴리곤 내부 여부 (Feature / FeatureCollection 모두 처리)
function _inSeoul(pt) {
    if (!seoulGeoJSON) return true; // 미로딩 → 차단 안 함
    if (seoulGeoJSON.type === 'Feature') {
        return turf.booleanPointInPolygon(pt, seoulGeoJSON);
    }
    return seoulGeoJSON.features.some(f => turf.booleanPointInPolygon(pt, f));
}

// 서비스 커버리지 체크
// - 서울 전역 허용
// - 경기도: 동탄·지제·구성·수원·성남·판교 반경 2km
function _inServiceArea(lat, lng) {
    const pt = turf.point([lng, lat]);
    if (_inSeoul(pt)) return true;
    return GTX_A_STATIONS
        .filter(st => GYEONGGI_GTX_NAMES.has(st.name))
        .some(st => turf.distance(pt, turf.point([st.lng, st.lat])) * 1000 <= 2000);
}

async function onMapClick(e) {
    if (guideMarker) { map.removeLayer(guideMarker); guideMarker = null; }

    if (!hintShown) {
        hintShown = true;
        const b1 = document.getElementById('hint-bubble-1');
        const b2 = document.getElementById('hint-bubble-2');
        b1?.classList.add('hint-visible');
        b2?.classList.add('hint-visible');
        setTimeout(() => {
            b1?.classList.remove('hint-visible');
            b2?.classList.remove('hint-visible');
        }, 2000);
    }

    const { lat, lng } = e.latlng;
    window._clickLat = lat;
    window._clickLng = lng;

    // 서비스 커버리지 외 차단
    if (!_inServiceArea(lat, lng)) {
        alert("GTX-A 역세권 외 지역입니다.\n서울 전역 또는 동탄·지제·구성·수원·성남·판교 반경 2km 이내만 분석 가능합니다.");
        return;
    }

    if (currentMarker) map.removeLayer(currentMarker);
    currentMarker = L.marker([lat, lng]).addTo(map);

    if (currentCircle) map.removeLayer(currentCircle);
    currentCircle = L.circle([lat, lng], {
        radius: 500,
        color: '#00BCD4',
        fillColor: '#00BCD4',
        fillOpacity: 0.05,
        weight: 1.5,
        dashArray: '6, 4'
    }).addTo(map);

    map.flyTo(
        map.unproject(map.project([lat, lng], 16).add([210, 0]), 16),
        16,
        { duration: 0.8 }
    );

    document.getElementById("info-panel").classList.remove("hidden");
    document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
    document.querySelector('.tab-btn[data-tab="location"]').classList.add('active');
    document.getElementById('tab-location').classList.remove('hidden');
    document.getElementById('tab-investment').classList.add('hidden');
    document.getElementById("address").innerHTML = '<span class="spinner"></span>로딩 중...';
    document.getElementById("zone").textContent = "용도지역: 로딩 중...";
    document.getElementById("landprice").textContent = "공시지가: 로딩 중...";

    try {
        const _safeJson = r => r.ok
            ? r.json().catch(() => ({}))
            : r.json().catch(() => ({}));

        const [geocode, infra, land, landuse, invest] = await Promise.all([
            fetch(`/api/geocode?lat=${lat}&lng=${lng}`).then(_safeJson).catch(() => ({})),
            fetch(`/api/infrastructure?lat=${lat}&lng=${lng}`).then(_safeJson).catch(() => ({ subway: { nearest: [], count: 0 }, schools: { count: 0, count_500m: 0 }, parks: { count: 0, count_500m: 0 }, hospitals: { count: 0, count_500m: 0, type_breakdown: {} } })),
            fetch(`/api/landprice?lat=${lat}&lng=${lng}`).then(_safeJson).catch(() => ({ land_price: null })),
            fetch(`/api/landuse?lat=${lat}&lng=${lng}`).then(_safeJson).catch(() => ({ zone_name: '정보 없음' })),
            fetch(`/api/investment?lat=${lat}&lng=${lng}`).then(_safeJson).catch(() => ({ error: 'fetch_failed' }))
        ]);

        currentData = { infrastructure: infra, landprice: land, landuse: landuse, address: geocode.address || "" };

        document.getElementById("address").textContent = geocode.address || "주소 없음";
        window.currentAddress = geocode.address || "";
        document.getElementById("zone").textContent = `용도지역: ${landuse.zone_name || "정보 없음"}`;
        document.getElementById("landprice").textContent = `공시지가: ${land.land_price ? land.land_price.toLocaleString() + "원/㎡" : "정보 없음"}`;

        const scores = calcScore(infra, land, landuse, invest);
        renderScoreChart(scores);
        renderBreakdown(scores);
        renderInvestment(invest);
        openSidebar();

        window.currentScores = scores;

        // 시뮬레이터 섹션 활성화 + 현재 용도지역 표시
        document.getElementById('simulator-section').classList.remove('hidden');
        document.getElementById('sim-current-zone-display').textContent =
            `현재: ${landuse?.zone_name || '정보 없음'}`;
        document.getElementById('sim-zone-select').value = '';
        document.getElementById('sim-transit-select').value = '0';
        document.getElementById('sim-result').classList.add('hidden');

    } catch (err) {
        console.error("데이터 로딩 실패:", err);
        document.getElementById("address").textContent = "데이터 로딩 실패";
    }
}

const SIM_ZONE_SCORES = {
    '제1종일반주거':  7,
    '제2종일반주거': 10,
    '제3종일반주거': 12,
    '준주거':        16,
    '상업지역':      18,  // 일반상업지역 기준
    '자연녹지':       4,
    '공업지역':      13,  // 일반공업지역 기준
};

function applySimulation() {
    const base = window.currentScores;
    if (!base) return;

    const zoneVal    = document.getElementById('sim-zone-select').value;
    const transitAdd = parseInt(document.getElementById('sim-transit-select').value) || 0;

    const newDev     = zoneVal ? (SIM_ZONE_SCORES[zoneVal] ?? base.dev) : base.dev;
    const newTransit = Math.min(base.transit + transitAdd, 25);
    const newTotal   = newTransit + newDev + base.aging + base.life + base.profit;
    const diff       = newTotal - base.total;

    if (scoreChart) {
        // dataset[0]: 원본 점수 복원
        scoreChart.data.datasets[0].data = [
            base.transit / 25 * 100,
            base.dev     / 20 * 100,
            base.aging   / 20 * 100,
            base.life    / 15 * 100,
            base.profit  / 20 * 100,
        ];

        // dataset[1]: 시뮬레이션 오버레이 (없으면 추가, 있으면 교체)
        const simDataset = {
            label: '시뮬레이션',
            data: [
                newTransit / 25 * 100,
                newDev     / 20 * 100,
                base.aging / 20 * 100,
                base.life  / 15 * 100,
                base.profit/ 20 * 100,
            ],
            backgroundColor: 'rgba(255, 140, 0, 0.15)',
            borderColor: 'rgba(255, 140, 0, 0.8)',
            borderWidth: 2,
            pointBackgroundColor: 'rgba(255, 140, 0, 0.9)',
        };
        if (scoreChart.data.datasets.length > 1) {
            scoreChart.data.datasets[1] = simDataset;
        } else {
            scoreChart.data.datasets.push(simDataset);
        }

        // 범례 표시
        scoreChart.options.plugins.legend.display = true;
        scoreChart.options.plugins.legend.labels  = {
            color: '#ccc',
            font: { size: 11 },
            boxWidth: 12,
            padding: 10,
        };
        scoreChart.update();
    }
    document.getElementById('score-total-badge').textContent = `${newTotal} / 100`;

    document.getElementById('sim-original-score').textContent = base.total;
    document.getElementById('sim-new-score').textContent      = newTotal;
    const diffEl = document.getElementById('sim-diff');
    diffEl.textContent  = diff >= 0 ? `+${diff}점` : `${diff}점`;
    diffEl.className    = diff >= 0 ? 'sim-diff-pos' : 'sim-diff-neg';
    document.getElementById('sim-result').classList.remove('hidden');
}

function resetSimulation() {
    if (!window.currentScores) return;

    if (scoreChart) {
        const base = window.currentScores;
        // 원본 데이터 복원
        scoreChart.data.datasets[0].data = [
            base.transit / 25 * 100,
            base.dev     / 20 * 100,
            base.aging   / 20 * 100,
            base.life    / 15 * 100,
            base.profit  / 20 * 100,
        ];
        // 시뮬레이션 데이터셋 제거
        scoreChart.data.datasets.splice(1);
        // 범례 숨김
        scoreChart.options.plugins.legend.display = false;
        scoreChart.update();
        document.getElementById('score-total-badge').textContent = `${base.total} / 100`;
    }

    document.getElementById('sim-zone-select').value    = '';
    document.getElementById('sim-transit-select').value = '0';
    document.getElementById('sim-result').classList.add('hidden');
}

function toggleAptBlock() {
    const block = document.getElementById('invest-apt-block');
    const btn = document.getElementById('apt-toggle-btn');
    const isHidden = block.classList.contains('hidden');
    block.classList.toggle('hidden');
    btn.textContent = isHidden ? '▼ 아파트 수익성 참고 데이터 닫기' : '▶ 아파트 수익성 참고 데이터 보기';
}

function renderInvestment(data) {
    const landBlock = document.getElementById('invest-land-block');
    const aptWrap = document.getElementById('invest-apt-wrap');
    const aptBlock = document.getElementById('invest-apt-block');
    const nearbySection = document.getElementById('nearby-section');

    if (!data || data.error) {
        document.getElementById('invest-dong').textContent = data?.message || '데이터 없음';
        landBlock.classList.add('hidden');
        aptWrap.classList.add('hidden');
        nearbySection.classList.add('hidden');
        return;
    }

    document.getElementById('invest-dong').textContent = `${data.dong} 기준 실거래 데이터`;

    // ── 토지 실거래가 블록 (메인) ──
    const lt = data.land_trade;
    landBlock.classList.remove('hidden');
    if (lt && lt.avg_price_per_m2 != null) {
        document.getElementById('invest-land-price').textContent =
            `${lt.avg_price_per_m2.toFixed(1)}만원/㎡`;
        document.getElementById('invest-land-price').title =
            `거래 ${lt.count != null ? lt.count : '-'}건 기반`;

        const confEl = document.getElementById('invest-land-conf');
        const confMap = { high: '높음 ✓', medium: '보통', low: '낮음 (표본 부족)' };
        confEl.textContent = (confMap[lt.confidence] || '-') + (lt.count != null ? ` · ${lt.count}건` : '');
        confEl.className = 'invest-value ' + (lt.confidence || '');

        if (lt.nearby && lt.nearby.length > 0) {
            nearbySection.classList.remove('hidden');
            const rows = lt.nearby.map(d => `
                <div class="nearby-row ${d.is_current ? 'current' : ''}">
                    <span class="nearby-dong">${d.dong}${d.is_current ? ' 📍' : ''}</span>
                    <span class="nearby-cap">${d.price != null ? d.price.toFixed(1) : '-'}만원/㎡</span>
                </div>
            `).join('');
            document.getElementById('nearby-table').innerHTML = rows;
        } else {
            nearbySection.classList.add('hidden');
        }
    } else {
        document.getElementById('invest-land-price').textContent = '해당 지역 거래 데이터 없음';
        document.getElementById('invest-land-price').title = '';
        document.getElementById('invest-land-conf').textContent = '-';
        nearbySection.classList.add('hidden');
    }

    // ── 평균 건축연도 ──
    const buildEl = document.getElementById('invest-buildyear');
    if (data.avg_build_year) {
        const age = 2026 - data.avg_build_year;
        buildEl.textContent = `${data.avg_build_year}년 (약 ${age}년 경과)`;
        buildEl.className = 'invest-value ' + (age >= 30 ? 'low' : age >= 20 ? 'medium' : 'high');
    } else {
        buildEl.textContent = '-';
        buildEl.className = 'invest-value';
    }

    // ── 아파트 수익성 블록 (참고용, 기본 접힘) ──
    if (data.apt) {
        aptWrap.classList.remove('hidden');
        aptBlock.classList.add('hidden');
        document.getElementById('apt-toggle-btn').textContent = '▶ 아파트 수익성 참고 데이터 보기';

        const apt = data.apt;
        document.getElementById('invest-rent').textContent =
            `${apt.avg_monthly_rent != null ? apt.avg_monthly_rent.toFixed(1) : '-'}만원/월 (전용 ${apt.avg_area != null ? apt.avg_area.toFixed(0) : '-'}㎡)`;
        document.getElementById('invest-noi').textContent =
            apt.noi_per_m2 != null ? `㎡당 ${apt.noi_per_m2.toFixed(1)}만원/년` : '-';
        document.getElementById('invest-saleprice').textContent =
            apt.sale_price_per_m2 ? `${(apt.sale_price_per_m2 / 10000).toFixed(1)}억원/㎡` : '-';

        const capEl = document.getElementById('invest-caprate');
        if (apt.cap_rate != null) {
            capEl.textContent = `${apt.cap_rate.toFixed(2)}%`;
            capEl.className = 'invest-value ' + (apt.cap_rate >= 4 ? 'high' : apt.cap_rate >= 2.5 ? 'medium' : 'low');
        } else {
            capEl.textContent = '-';
            capEl.className = 'invest-value';
        }

        const confEl2 = document.getElementById('invest-confidence');
        const confMap2 = { high: '높음 ✓', medium: '보통', low: '낮음 (표본 부족)' };
        confEl2.textContent = confMap2[apt.confidence] || '-';
        confEl2.className = 'invest-value ' + (apt.confidence || '');

        if (apt.warning) {
            document.getElementById('invest-rent').textContent += ` ⚠️ ${apt.warning}`;
        }
    } else {
        aptWrap.classList.add('hidden');
    }
}

async function getRecommendation() {
    const select = document.getElementById("goal-select").value;
    const custom = document.getElementById("goal-custom").value;
    const goal = custom || select;
    const zoneAssumption = document.getElementById("zone-change-select").value;
    const trafficAssumption = document.getElementById("traffic-bonus-select").value;

    if (!goal) {
        alert("개발 목표를 선택하거나 입력해주세요.");
        return;
    }
    if (!currentData.infrastructure) {
        alert("먼저 지도에서 부지를 클릭해주세요.");
        return;
    }

    document.getElementById("result-section").classList.remove("hidden");
    document.getElementById("recommendation-result").textContent = "Gemini 분석 중...";
    document.getElementById("validation-warning").classList.add("hidden");

    try {
        const response = await fetch("/api/recommend", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                goal,
                data: currentData,
                scores: window.currentScores,
                address: window.currentAddress || "",
                zone_assumption: zoneAssumption,
                traffic_assumption: trafficAssumption
            })
        });

        if (!response.ok) {
            const status = response.status;
            let msg = "추천 실패. 다시 시도해주세요.";
            if (status === 503) msg = "AI 서버가 일시적으로 혼잡합니다. 잠시 후 다시 시도해주세요.";
            else if (status === 429) msg = "요청이 너무 많습니다. 잠시 후 다시 시도해주세요.";
            document.getElementById("recommendation-result").innerHTML = msg;
            return;
        }

        const result = await response.json();
        document.getElementById("recommendation-result").innerHTML = marked.parse(result.recommendation);

        // 용도 검증 경고
        const warnEl = document.getElementById("validation-warning");
        if (result.validation_warning) {
            warnEl.textContent = result.validation_warning;
            warnEl.classList.remove("hidden");
        } else {
            warnEl.classList.add("hidden");
        }
    } catch (err) {
        document.getElementById("recommendation-result").innerHTML =
            "네트워크 오류가 발생했습니다. 인터넷 연결을 확인해주세요.";
    }
}

function downloadPDF() {
    const recommendation = document.getElementById('recommendation-result').innerHTML;
    if (!recommendation || recommendation === 'Gemini 분석 중...') {
        alert('먼저 AI 추천을 받아주세요.');
        return;
    }

    const address = window.currentAddress || '부지';
    const scores = window.currentScores || {};

    const printWindow = window.open('', '_blank');
    printWindow.document.write(`
<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<title>Gen-City 분석 보고서</title>
<style>
    body { font-family: 'Apple SD Gothic Neo', 'Malgun Gothic', sans-serif; padding: 40px; color: #222; max-width: 800px; margin: 0 auto; }
    h1 { color: #00838f; font-size: 20px; margin-bottom: 4px; }
    .subtitle { color: #888; font-size: 12px; margin-bottom: 24px; }
    .score-box { background: #f5f5f5; border-radius: 8px; padding: 16px; margin-bottom: 24px; }
    .score-total { font-size: 24px; font-weight: bold; color: #00838f; }
    .score-detail { font-size: 12px; color: #555; margin-top: 8px; line-height: 2; }
    .result { font-size: 13px; line-height: 1.9; color: #333; }
    .result h1, .result h2, .result h3 { color: #00838f; font-size: 15px; font-weight: bold; margin: 20px 0 8px; }
    .footer { margin-top: 40px; font-size: 10px; color: #aaa; border-top: 1px solid #eee; padding-top: 12px; }
</style>
</head>
<body>
    <h1>Gen-City | GTX-A 토지이용계획 분석 보고서</h1>
    <p class="subtitle">부지 주소: ${address}</p>
    <div class="score-box">
        <div class="score-total">종합 점수: ${scores.total ?? '-'} / 100</div>
        <div class="score-detail">
            GTX/교통 ${scores.transit ?? '-'}/25 &nbsp;|&nbsp;
            개발가능성 ${scores.dev ?? '-'}/20 &nbsp;|&nbsp;
            노후도 ${scores.aging ?? '-'}/20 &nbsp;|&nbsp;
            생활인프라 ${scores.life ?? '-'}/15 &nbsp;|&nbsp;
            수익성 ${scores.profit ?? '-'}/20
        </div>
    </div>
    <div class="result">${recommendation}</div>
    <div class="footer">본 보고서는 Gen-City AI 분석 결과이며, 실제 개발 계획 수립 시 전문가 검토가 필요합니다.</div>
</body>
</html>
    `);
    printWindow.document.close();
    printWindow.onload = () => { printWindow.print(); };
}

document.addEventListener("DOMContentLoaded", initMap);

function toggleGoalInput() {
    const area = document.getElementById('goal-input-area');
    const btn = document.getElementById('ai-cta-btn');
    const isHidden = area.classList.contains('hidden');
    area.classList.toggle('hidden');
    btn.textContent = isHidden ? '▼ 입력창 닫기' : '🤖 AI 개발 방향 추천받기';
}

// "직접 입력" 선택 시 텍스트 입력창 포커스
document.getElementById('goal-select').addEventListener('change', function () {
    if (this.value === '') {
        const custom = document.getElementById('goal-custom');
        custom.focus();
        custom.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
});

function openLimitModal() {
    document.getElementById('limit-modal').classList.remove('hidden');
}
function closeLimitModal() {
    document.getElementById('limit-modal').classList.add('hidden');
}
document.getElementById('limit-modal').addEventListener('click', function(e) {
    if (e.target === this) closeLimitModal();
});
