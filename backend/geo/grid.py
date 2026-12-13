import math

def offset(lat, lng, east, north):
    # Small-area equirectangular approximation. Not suitable for high latitudes.
    return [round(lng + east/(111320*math.cos(math.radians(lat))), 7), round(lat+north/110574, 7)]

def roads(lat,lng):
    features=[]
    for k in range(-5,6):
        for vertical in (False,True):
            p=[offset(lat,lng,k*125,t*125) if vertical else offset(lat,lng,t*125,k*125) for t in range(-5,6)]
            features.append({'type':'Feature','geometry':{'type':'LineString','coordinates':p},'properties':{'kind':'primary' if k%3==0 else 'local'}})
    return {'type':'FeatureCollection','features':features}
