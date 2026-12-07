import os
import addon_utils
import bpy
import gpu
#import bgl
from mathutils import Vector, Matrix
import bmesh

import sys
import argparse
import cv2
import numpy as np
import platform
#import latk

from . import latk
from . latk import *
from . latk_tools import *
from . latk_mtl import *
from . latk_mesh import *
from . latk_draw import *
from . latk_rw import *
from . latk_svg import *
#from . latk_binvox import *

from skimage.morphology import skeletonize
from mathutils import Vector, Quaternion
from collections import namedtuple
import random
import itertools

import h5py
import skeletor as sk
import trimesh
from scipy.spatial.distance import cdist
from scipy.spatial import Delaunay
from scipy.spatial import cKDTree
import scipy.ndimage as nd
from pyntcloud import PyntCloud 
import pandas as pd
import pdb
import networkx as nx
import jellyfish
from random import uniform as rnd

from . growing_neural_gas.neuralgas import *

platform_system = platform.system().lower()
platform_processor = platform.processor().lower()
platform_machine = platform.machine().lower()

try:
    if (sys.version_info.major == 3):
        if (sys.version_info.minor == 10):
            if (platform_system == "windows" and platform_processor.startswith("intel64")):
                from . skeleton_tracing.swig.bin.python310.win.x64.trace_skeleton import *
            elif (platform_system == "linux" and platform_processor == "x86_64"):
                from . skeleton_tracing.swig.bin.python310.linux.x64.trace_skeleton import *
            elif (platform_system == "linux" and platform_processor == "aarch64"):
                from . skeleton_tracing.swig.bin.python310.linux.arm.trace_skeleton import *
            elif (platform_system == "darwin" and platform_processor == "arm"):
                from . skeleton_tracing.swig.bin.python310.mac.arm.trace_skeleton import *
            elif (platform_system == "darwin" and platform_processor == "i386"):
                from . skeleton_tracing.swig.bin.python310.mac.x64.trace_skeleton import *
            else:
                from . skeleton_tracing.py.trace_skeleton import *
        elif (sys.version_info.minor == 11):
            if (platform_system == "windows" and platform_processor.startswith("intel64")):
                from . skeleton_tracing.swig.bin.python311.win.x64.trace_skeleton import *
            elif (platform_system == "linux" and platform_processor == "x86_64"):
                from . skeleton_tracing.swig.bin.python311.linux.x64.trace_skeleton import *
            elif (platform_system == "linux" and platform_processor == "aarch64"):
                from . skeleton_tracing.swig.bin.python311.linux.arm.trace_skeleton import *
            elif (platform_system == "darwin" and platform_processor == "arm"):
                from . skeleton_tracing.swig.bin.python311.mac.arm.trace_skeleton import *
            elif (platform_system == "darwin" and platform_processor == "i386"):
                from . skeleton_tracing.swig.bin.python311.mac.x64.trace_skeleton import *
            else:
                from . skeleton_tracing.py.trace_skeleton import *
        elif (sys.version_info.minor == 13):
            if (platform_system == "windows" and platform_processor.startswith("intel64")):
                from . skeleton_tracing.swig.bin.python313.win.x64.trace_skeleton import *
            elif (platform_system == "linux" and platform_processor == "x86_64"):
                from . skeleton_tracing.swig.bin.python313.linux.x64.trace_skeleton import *
            elif (platform_system == "linux" and platform_processor == "aarch64"):
                from . skeleton_tracing.swig.bin.python313.linux.arm.trace_skeleton import *
            elif (platform_system == "darwin" and platform_processor == "arm"):
                from . skeleton_tracing.swig.bin.python313.mac.arm.trace_skeleton import *
            elif (platform_system == "darwin" and platform_processor == "i386"):
                from . skeleton_tracing.swig.bin.python313.mac.x64.trace_skeleton import *
            else:
                from . skeleton_tracing.py.trace_skeleton import *
        else:
            from . skeleton_tracing.py.trace_skeleton import *
    else:
        from . skeleton_tracing.py.trace_skeleton import *
except Exception:
    from . skeleton_tracing.py.trace_skeleton import *

'''
try:
    from . skeleton_tracing.swig.trace_skeleton import *
except Exception as error:
    print(error)
    from . skeleton_tracing.py.trace_skeleton import *
'''

#from . import binvox_rw
from . vox2vox import binvox_rw
from . latk_onnx import *
from . latk_pytorch import *

def findAddonPath(name=None):
    #if not name:
        #name = __name__
    for mod in addon_utils.modules():
        if mod.bl_info["name"] == name:
            url = mod.__file__
            return os.path.dirname(url)
    return None

def getModelPath(name, url):
    return os.path.join(findAddonPath(name), url)

def group_points_into_strokes(points, radius, minPointsCount):
    strokeGroups = []
    unassigned_points = set(range(len(points)))

    while len(unassigned_points) > 0:
        strokeGroup = [next(iter(unassigned_points))]
        unassigned_points.remove(strokeGroup[0])

        for i in range(len(points)):
            if i in unassigned_points and cdist([points[i]], [points[strokeGroup[-1]]])[0][0] < radius:
                strokeGroup.append(i)
                unassigned_points.remove(i)

        if (len(strokeGroup) >= minPointsCount):
            strokeGroup = list(dict.fromkeys(strokeGroup)) # remove duplicates
            strokeGroups.append(strokeGroup)

        print("Found " + str(len(strokeGroups)) + " strokeGroups, " + str(len(unassigned_points)) + " points remaining.")
    return strokeGroups

def getGpPointMatrix(gp, matrix_world=None):
    # Grease Pencil point positions are in the GP object's local space, but source verts
    # arrive in the source object's local space. A new GP object is created at the 3D
    # cursor, so gp.matrix_world is not always identity: undo it or the strokes end up
    # offset from the source object by the cursor location.
    mat = gp.matrix_world.inverted_safe()
    if matrix_world:
        mat = mat @ matrix_world
    return mat

def checkForMesh(verts, faces):
    mesh = None
    
    try: 
        mesh = trimesh.Trimesh(verts, faces)
    except:
        tri = Delaunay(verts)
        mesh = trimesh.Trimesh(tri.points, tri.simplices) 
    
    return mesh   

def neuralGasGen(verts, colors=None, matrix_world=None, max_neurons=100000, max_iter=100, max_age=10, eb=0.1, en=0.006, alpha=0.5, beta=0.995, l=20):
    latk_settings = bpy.context.scene.latk_settings

    gp = getActiveGp()
    layer = getActiveLayer()
    if not layer:
        layer = gp.data.layers.new(name="meshToGp")
    frame = getActiveFrame()
    if not frame or frame.frame_number != currentFrame():
        frame = layer.frames.new(currentFrame())

    mat = getGpPointMatrix(gp, matrix_world)

    # 1. Generate GNG
    gas = GrowingNeuralGas(verts, max_neurons=max_neurons, max_iter=max_iter, max_age=max_age, eb=eb, en=en, alpha=alpha, beta=beta, l=l)
    gng = gas.learn()

    # 2. get edge indices
    edgeIndices = []
    for edge in gng.es:
        edgeIndices.append((edge.source, edge.target))

    # 3. merge edges with matching indices
    reps = 10

    for i in range(0, reps):
        newEdgeIndices = []
        consumed = set()

        for k in range(len(edgeIndices)):
            if k in consumed:
                continue
            edge = edgeIndices[k]

            for j in range(k + 1, len(edgeIndices)):
                if j in consumed:
                    continue
                matchEdge = edgeIndices[j]
                if (edge[1] == matchEdge[0]):
                    consumed.add(j)
                    edge = edge + matchEdge
                    break
                elif (edge[0] == matchEdge[1]):
                    consumed.add(j)
                    edge = matchEdge + edge
                    break

            edge = list(dict.fromkeys(edge)) # this removes repeated indices
            #edge.sort()

            newEdgeIndices.append(edge)

        edgeIndices = newEdgeIndices

    # 4. Get points from indices
    edgeList = []

    for edge in edgeIndices:
        points = []
        
        for index in edge:
            points.append(gng.vs[index]["weight"])
        
            #points = sorted(points, key=lambda point: distance(point, points[0]))
            edgeList.append(points)

    allPoints = []

    for edge in edgeList:
        for point in edge:
            allPoints.append(point) # untransformed, to match the space verts are in

    strokeColors = transferVertexColors(verts, colors, allPoints)
    strokeColorCounter = 0

    for edge in edgeList:
        frame.drawing.add_strokes(sizes=[len(edge)])
        stroke = frame.drawing.strokes[-1]
        stroke.material_index = gp.active_material_index

        for i, point in enumerate(edge):
            #point = matrixWorldInverted @ Vector((point[0], point[2], point[1]))
            #point = (point[0], point[1], point[2])
            point = mat @ Vector(point)
            pressure = 1.0
            strength = 1.0
            createPoint(stroke, i, point, pressure, strength, strokeColors[strokeColorCounter])
            strokeColorCounter += 1

    bpy.data.grease_pencils[gp.name].stroke_depth_order = "3D"
    
    return gp

def neuralGasGen2(verts, colors=None, matrix_world=None, max_neurons=100000, max_iter=100, max_age=10, eb=0.1, en=0.006, alpha=0.5, beta=0.995, l=20, radius=2, minPointsCount=5):
    latk_settings = bpy.context.scene.latk_settings

    gp = getActiveGp()
    layer = getActiveLayer()
    if not layer:
        layer = gp.data.layers.new(name="meshToGp")
    frame = getActiveFrame()
    if not frame or frame.frame_number != currentFrame():
        frame = layer.frames.new(currentFrame())

    mat = getGpPointMatrix(gp, matrix_world)

    gas = GrowingNeuralGas(verts, max_neurons=max_neurons, max_iter=max_iter, max_age=max_age, eb=eb, en=en, alpha=alpha, beta=beta, l=l)
    gng = gas.learn()

    verts = []
    for vert in gng.vs:
        verts.append(vert["weight"])

    strokeGroups = group_points_into_strokes(verts, radius, minPointsCount)

    lastColor = (1,1,1,1)
    for strokeGroup in strokeGroups:
        strokeColors = []
        for i in range(0, len(strokeGroup)):
            try:
                newColor = colors[strokeGroup[i]]
                strokeColors.append(newColor)
                lastColor = newColor
            except:
                strokeColors.append((0,1,0,1)) #lastColor)

        frame.drawing.add_strokes(sizes=[len(strokeGroup)])
        stroke = frame.drawing.strokes[-1]
        stroke.material_index = gp.active_material_index

        for i, strokeIndex in enumerate(strokeGroup):
            point = mat @ Vector(verts[strokeIndex])

            pressure = 1.0
            strength = 1.0
            createPoint(stroke, i, point, pressure, strength, strokeColors[i])

    bpy.data.grease_pencils[gp.name].stroke_depth_order = "3D"

    return gp

def similar2(a, b):
    return jellyfish.jaro_distance(a, b)

def neuralGasGen3(verts, colors=None, matrix_world=None, max_neurons=100000, max_iter=100, max_age=10, eb=0.1, en=0.006, alpha=0.5, beta=0.995, l=20, radius=2, minPointsCount=5):
    latk_settings = bpy.context.scene.latk_settings

    gp = getActiveGp()
    layer = getActiveLayer()
    if not layer:
        layer = gp.data.layers.new(name="meshToGp")
    frame = getActiveFrame()
    if not frame or frame.frame_number != currentFrame():
        frame = layer.frames.new(currentFrame())

    mat = getGpPointMatrix(gp, matrix_world)

    gas = GrowingNeuralGas(verts, max_neurons=max_neurons, max_iter=max_iter, max_age=max_age, eb=eb, en=en, alpha=alpha, beta=beta, l=l)
    gng = gas.learn()

    verts = []
    for vert in gng.vs:
        verts.append(vert["weight"])

    edges = []
    for edge in gng.es:
        edges.append((edge.source, edge.target))

    lengths = []
    for edge in edges:
        lengths.append(getDistance(verts[edge[0]], verts[edge[1]]))

    print(str(len(verts)) + ", " + str(len(edges)) + ", " + str(len(lengths)))

    g = nx.Graph()
    for edge, L in zip(edges, lengths):
        g.add_edge(*edge, length=L)

    strokeCounter = 0
    similarityScores = []

    numStrokes = 100
    minStrokePoints = 10
    maxStrokePoints = 9999
    maxSimilarity = 0.8    

    while strokeCounter < numStrokes:
        points = []
        similarity = []

        start = int(rnd(0, len(verts) - 2))
        end = start + 1

        try:
            # run the shortest path query using length for edge weight
            path = nx.shortest_path(g, source=start, target=end, weight='length')

            for index in path:
                vert = verts[index]
                similarity.append(str(index))

                #col = mesh.visual.vertex_colors[index]
                #col = (float(col[0])/255.0, float(col[1])/255.0, float(col[2])/255.0, float(col[3])/255.0)
                # TODO find out why colors are too light
                #col = (col[0] * col[0], col[1] * col[1], col[2] * col[2], col[3])
                col = (1,1,1,1)

                newVert = mat @ Vector((-vert[0], vert[2], vert[1]))

                pressure = 1.0
                strength = 1.0
                lp = latk.LatkPoint(co=newVert, pressure=pressure, strength=strength, col=col)

                points.append(lp)
                
                if (len(points) >= maxStrokePoints):
                    break
        except:
            print("Skipped stroke: No path from start to end.")
            pass

        if (len(points) >= minStrokePoints):  
            readyToAdd = True

            similarityString = ' '.join(map(str, similarity))

            if (checkSimilarity == True):
                for score in similarityScores:
                    similarityTest = similar2(score, similarityString)
                    if (similarityTest > maxSimilarity):
                        readyToAdd = False
                        print("Skipped stroke: Failed similarity test (" + str(similarityTest) + ").")
                        break

            if (readyToAdd):
                similarityScores.append(similarityString)

                frame.drawing.add_strokes(sizes=[len(points)])
                stroke = frame.drawing.strokes[-1]
                stroke.material_index = gp.active_material_index

                for idx, lp in enumerate(points):
                    createPoint(stroke, idx, lp.co, lp.pressure, lp.strength, lp.vertex_color)

                strokeCounter += 1
                print("Added stroke " + str(strokeCounter) + " / " + str(numStrokes) + ".")

    bpy.data.grease_pencils[gp.name].stroke_depth_order = "3D"

    return gp

def strokeGen(verts, colors, matrix_world=None, radius=2, minPointsCount=5): #, origin=None): #limitPalette=32):
    latk_settings = bpy.context.scene.latk_settings

    gp = getActiveGp()
    layer = getActiveLayer()
    if not layer:
        layer = gp.data.layers.new(name="meshToGp")
    frame = getActiveFrame()
    if not frame or frame.frame_number != currentFrame():
        frame = layer.frames.new(currentFrame())

    mat = getGpPointMatrix(gp, matrix_world)

    strokeGroups = group_points_into_strokes(verts, radius, minPointsCount)

    lastColor = (1,1,1,1)
    for strokeGroup in strokeGroups:
        strokeColors = []
        for i in range(0, len(strokeGroup)):
            try:
                newColor = colors[strokeGroup[i]]
                strokeColors.append(newColor)
                lastColor = newColor
            except:
                strokeColors.append((0,1,0,1)) #lastColor)
        '''
        if (limitPalette == 0):
            createColor(color)
        else:
            createAndMatchColorPalette(color, limitPalette, 5) # num places
        '''

        frame.drawing.add_strokes(sizes=[len(strokeGroup)])
        stroke = frame.drawing.strokes[-1]
        stroke.material_index = gp.active_material_index

        for i, strokeIndex in enumerate(strokeGroup):
            point = mat @ Vector(verts[strokeIndex])

            pressure = 1.0
            strength = 1.0
            createPoint(stroke, i, point, pressure, strength, strokeColors[i])

    bpy.data.grease_pencils[gp.name].stroke_depth_order = "3D"

    return gp

def contourGen(verts, faces, matrix_world):
    latk_settings = bpy.context.scene.latk_settings

    la = latk.Latk(init=False)

    gp = getActiveGp()
    layer = getActiveLayer()
    if not layer:
        layer = gp.data.layers.new(name="meshToGp")
    frame = getActiveFrame()
    if not frame or frame.frame_number != currentFrame():
        frame = layer.frames.new(currentFrame())

    mat = getGpPointMatrix(gp, matrix_world)

    mesh = checkForMesh(verts, faces)

    bounds = getDistance(mesh.bounds[0], mesh.bounds[1])

    # generate a set of contour lines at regular intervals
    interval = bounds * 0.01 #0.03  #0.1 # the spacing between contours
    print("Interval: " + str(interval))

    # x, z
    slice_range = np.arange(mesh.bounds[0][2], mesh.bounds[1][2], interval)
    # y
    #slice_range = np.arange(mesh.bounds[0][1], mesh.bounds[0][2], interval)

    # loop over the z values and generate a contour at each level
    for slice_pos in slice_range:
        # x
        #slice_mesh = mesh.section(plane_origin=[slice_pos, 0, 0], plane_normal=[1, 0, 0])
        # y
        #slice_mesh = mesh.section(plane_origin=[0, slice_pos, 0], plane_normal=[0, 1, 0])
        # z
        slice_mesh = mesh.section(plane_origin=[0, 0, slice_pos], plane_normal=[0, 0, 1])
        
        if slice_mesh != None:
            for entity in slice_mesh.entities:
                frame.drawing.add_strokes(sizes=[len(entity.points)])
                stroke = frame.drawing.strokes[-1]
                stroke.material_index = gp.active_material_index

                for i, index in enumerate(entity.points):
                    vert = mat @ Vector(slice_mesh.vertices[index])
                    createPoint(stroke, i, vert, 1.0, 1.0)

    #fromLatkToGp(la, resizeTimeline=False)
    #setThickness(latk_settings.thickness)

    bpy.data.grease_pencils[gp.name].stroke_depth_order = "3D"

    return gp

def skelGen(verts, faces, matrix_world):
    latk_settings = bpy.context.scene.latk_settings

    la = latk.Latk(init=False)

    gp = getActiveGp()
    layer = getActiveLayer()
    if not layer:
        layer = gp.data.layers.new(name="meshToGp")
    frame = getActiveFrame()
    if not frame or frame.frame_number != currentFrame():
        frame = layer.frames.new(currentFrame())

    mat = getGpPointMatrix(gp, matrix_world)

    mesh = checkForMesh(verts, faces)

    fixed = sk.pre.fix_mesh(mesh, remove_disconnected=5, inplace=False)
    skel = sk.skeletonize.by_wavefront(fixed, waves=1, step_size=1)

    for entity in skel.skeleton.entities:
        frame.drawing.add_strokes(sizes=[len(entity.points)])
        stroke = frame.drawing.strokes[-1]
        stroke.material_index = gp.active_material_index

        for i, index in enumerate(entity.points):
            vert = mat @ Vector(skel.vertices[index])
            createPoint(stroke, i, vert, 1.0, 1.0)

    #fromLatkToGp(la, resizeTimeline=False)
    #setThickness(latk_settings.thickness)

    bpy.data.grease_pencils[gp.name].stroke_depth_order = "3D"

    return gp

def differenceEigenvalues(verts): #, k_n=50, thresh=0.03):
    latk_settings = bpy.context.scene.latk_settings
    # MIT License Copyright (c) 2015 Dena Bazazian Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions: The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software. THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

    pdVerts = pd.DataFrame(verts, columns=["x", "y", "z"])
    pcd1 = PyntCloud(pdVerts)
        
    # define hyperparameters
    k_n = latk_settings.edges_k_n # 50
    thresh = latk_settings.edges_thresh # 0.03

    pcd_np = np.zeros((len(pcd1.points), 6))

    # find neighbors
    kdtree_id = pcd1.add_structure("kdtree")
    k_neighbors = pcd1.get_neighbors(k=k_n, kdtree=kdtree_id) 

    # calculate eigenvalues
    ev = pcd1.add_scalar_field("eigen_values", k_neighbors=k_neighbors)

    x = pcd1.points['x'].values 
    y = pcd1.points['y'].values 
    z = pcd1.points['z'].values 

    e1 = pcd1.points['e3('+str(k_n+1)+')'].values
    e2 = pcd1.points['e2('+str(k_n+1)+')'].values
    e3 = pcd1.points['e1('+str(k_n+1)+')'].values

    sum_eg = np.add(np.add(e1,e2),e3)
    sigma = np.divide(e1,sum_eg)
    sigma_value = sigma

    # visualize the edges
    sigma = sigma>thresh

    # Save the edges and point cloud
    thresh_min = sigma_value < thresh
    sigma_value[thresh_min] = 0
    thresh_max = sigma_value > thresh
    sigma_value[thresh_max] = 255

    pcd_np[:,0] = x
    pcd_np[:,1] = y
    pcd_np[:,2] = z
    pcd_np[:,3] = sigma_value

    edge_np = np.delete(pcd_np, np.where(pcd_np[:,3] == 0), axis=0) 
    print(len(edge_np))

    clmns = ['x','y','z','red','green','blue']
    #pcd_pd = pd.DataFrame(data=pcd_np,columns=clmns)
    #pcd_pd['red'] = sigma_value.astype(np.uint8)

    #pcd_points = PyntCloud(pcd_pd)
    #edge_points = PyntCloud(pd.DataFrame(data=edge_np,columns=clmns))

    #PyntCloud.to_file(edge_points, outputPath) # Save just the edge points
    newVerts = edge_np[:, :3].tolist()

    return newVerts

def strokeGen_orig(obj=None, strokeLength=1, strokeGaps=10.0, shuffleOdds=1.0, spreadPoints=0.1, limitPalette=32):
    if not obj:
        obj = ss()
    mesh = obj.data
    mat = obj.matrix_world
    #~
    gp = getActiveGp()
    layer = getActiveLayer()
    if not layer:
        layer = gp.data.layers.new(name="meshToGp")
    frame = getActiveFrame()
    if not frame or frame.frame_number != currentFrame():
        frame = layer.frames.new(currentFrame())
    #~
    images = None
    try:
        images = getUvImages()
    except:
        pass
    #~
    allPoints, allColors = getVertsAndColorsAlt(target=obj, useWorldSpace=True, useColors=True, useBmesh=False)
    #~
    pointSeqsToAdd = []
    colorsToAdd = []
    for i in range(0, len(allPoints), strokeLength):
        color = None
        if not images:
            try:
                color = allColors[i]
            except:
                color = getColorExplorer(obj, i)
        else:
            try:
                color = getColorExplorer(obj, i, images)
            except:
                color = getColorExplorer(obj, i)
        colorsToAdd.append(color)
        #~
        pointSeq = []
        for j in range(0, strokeLength):
            #point = allPoints[i]
            try:
                point = allPoints[i+j]
                if (len(pointSeq) == 0 or getDistance(pointSeq[len(pointSeq)-1], point) < strokeGaps):
                    pointSeq.append(point)
            except:
                break
        if (len(pointSeq) > 0): 
            pointSeqsToAdd.append(pointSeq)
    for i, pointSeq in enumerate(pointSeqsToAdd):
        color = colorsToAdd[i]
        #createColor(color)
        if (limitPalette == 0):
            createColor(color)
        else:
            createAndMatchColorPalette(color, limitPalette, 5) # num places
        if (random.random() < shuffleOdds):
            random.shuffle(pointSeq)

        frame.drawing.add_strokes(sizes=[len(pointSeq)])
        stroke = frame.drawing.strokes[-1]
        stroke.material_index = gp.active_material_index

        for j, point in enumerate(pointSeq):
            x = point[0] + (random.random() * 2.0 * spreadPoints) - spreadPoints
            y = point[2] + (random.random() * 2.0 * spreadPoints) - spreadPoints
            z = point[1] + (random.random() * 2.0 * spreadPoints) - spreadPoints
            pressure = 1.0
            strength = 1.0
            createPoint(stroke, j, (x, y, z), pressure, strength)

def scale_numpy_array(arr, min_v, max_v):
    new_range = (min_v, max_v)
    max_range = max(new_range)
    min_range = min(new_range)

    scaled_unit = (max_range - min_range) / (np.max(arr) - np.min(arr))
    return arr * scaled_unit - np.min(arr) * scaled_unit + min_range

def resizeVoxels(voxel, shape):
    ratio = shape[0] / voxel.shape[0]
    voxel = nd.zoom(voxel,
            ratio,
            order=1, 
            mode='nearest')
    voxel[np.nonzero(voxel)] = 1.0
    return voxel

def getAveragePositionObj(obj=None, applyTransforms=False):
    if not obj:
        obj = ss()
    if (applyTransforms == True):
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    return getAveragePosition(obj.data.vertices, obj.matrix_world)

def getAveragePosition(verts, matrix_world=None):
    verts_np = np.array(verts, dtype=np.float64)
    if matrix_world:
        mat = np.array(matrix_world)[:3, :3]
        trans = np.array(matrix_world.translation)
        verts_np = verts_np @ mat.T + trans
    avg = np.mean(verts_np, axis=0)
    return Vector(avg)

def transferVertexColors(sourceVerts, sourceColors, destVerts):
    sourceVerts = np.array(sourceVerts)
    sourceColors = np.array(sourceColors)
    destVerts = np.array(destVerts)

    # cKDTree raises on an empty cloud rather than returning nothing, and either
    # side can come back empty when a stage upstream finds no points at all.
    if (len(sourceVerts) == 0 or len(destVerts) == 0):
        return np.empty((0, sourceColors.shape[1] if (sourceColors.ndim == 2) else 4))

    tree = cKDTree(sourceVerts)

    _, indices = tree.query(destVerts) #, k=1)

    destColors = sourceColors[indices]

    return destColors

def getBinvoxTransform(verts, dims=256):
    # The single definition of how source verts map into the voxel grid, used forwards by
    # vertsToBinvox() and backwards by doInference003(). The bounding box corner goes to
    # the grid origin and the longest axis fills the grid, so aspect ratio is preserved
    # and resolution isn't wasted on empty space, wherever the geometry sits in space.
    # Voxel index to vert is origin + voxel * scale; vert to voxel index is the inverse.
    verts_np = np.array(verts, dtype=np.float64)
    origin = verts_np.min(axis=0)
    span = float((verts_np.max(axis=0) - origin).max())
    if (span == 0.0):
        span = 1.0
    return origin, span / float(dims - 1)

def vertsToBinvox(verts, dims=256, doFilter=False, axis='xyz'):
    shape = (dims, dims, dims)
    data = np.zeros(shape, dtype=bool)
    translate = (0, 0, 0)
    scale = 1
    axis_order = axis
    bv = binvox_rw.Voxels(data, shape, translate, scale, axis_order)

    origin, gridScale = getBinvoxTransform(verts, dims=dims)
    verts = (np.array(verts, dtype=np.float64) - origin) / gridScale

    verts_int = np.clip(np.array(verts, dtype=int), 0, dims-1)
    data[verts_int[:, 0], verts_int[:, 1], verts_int[:, 2]] = True

    if (doFilter == True):
        for i in range(0, 1): # 1
            nd.binary_dilation(bv.data.copy(), output=bv.data)

        for i in range(0, 3): # 3
            nd.sobel(bv.data.copy(), output=bv.data)

        nd.median_filter(bv.data.copy(), size=4, output=bv.data) # 4

        for i in range(0, 2): # 2
            nd.laplace(bv.data.copy(), output=bv.data)

        for i in range(0, 0): # 0
            nd.binary_erosion(bv.data.copy(), output=bv.data)

    return bv

'''
def binvoxToVerts(voxel, dims=256, axis='xyz'):
    verts = []
    for x in range(0, dims):
        for y in range(0, dims):
            for z in range(0, dims):
                if (voxel.data[x][y][z] == True):
                    verts.append([x, y, z])
    return verts
'''

def binvoxToH5(voxel, dims=256):
    shape=(dims, dims, dims)   
    voxel_data = voxel.data.astype(float) #voxel.data.astype(np.float)
    if shape is not None and voxel_data.shape != shape:
        voxel_data = resize(voxel.data.astype(np.float64), shape)
    return voxel_data

def h5ToBinvox(data, dims=256):
    data = np.rint(data).astype(np.uint8)
    shape = (dims, dims, dims) #data.shape
    translate = [0, 0, 0]
    scale = 1.0
    axis_order = 'xzy'
    return binvox_rw.Voxels(data, shape, translate, scale, axis_order)

def writeTempH5(data, url="output.im"):
    url = os.path.join(bpy.app.tempdir, url)
    f = h5py.File(url, 'w')
    # more compression options: https://docs.h5py.org/en/stable/high/dataset.html
    f.create_dataset('data', data=data, compression='gzip')
    f.flush()
    f.close()

def readTempH5(url="output.im"):
    url = os.path.join(bpy.app.tempdir, url)
    return h5py.File(url, 'r').get('data')[()]

def writeTempBinvox(data, dims=256, url="output.binvox"):
    url = os.path.join(bpy.app.tempdir, url)
    shape = (dims, dims, dims) #data.shape
    # inference returns (batch, channel, x, y, z), so drop the leading axes
    data = np.rint(data).astype(np.uint8).reshape(shape)
    translate = [0, 0, 0]
    scale = 1.0
    # our arrays are indexed [x][y][z], as built by vertsToBinvox(). Declaring that lets
    # write() reorder to the xzy layout the binvox format stores on disk.
    axis_order = 'xyz'
    voxel = binvox_rw.Voxels(data, shape, translate, scale, axis_order)

    with open(url, 'bw') as f:
        voxel.write(f)

def readTempBinvox(dims=256, axis='xyz', url="output.binvox"):
    url = os.path.join(bpy.app.tempdir, url)
    voxel = None
    print("Reading from: " + url)
    with open(url, 'rb') as f:
        voxel = binvox_rw.read_as_3d_array(f, True) # fix coords, back to [x][y][z]
    verts = np.argwhere(voxel.data).tolist() # indices where True, as [x, y, z]
    return verts

def npToCv(img):
    return cv2.cvtColor(img, cv2.COLOR_RGB2BGR)

def cvToNp(img):
    return np.asarray(img)

def cvToBlender(img):
    rgb_image = cv2.cvtColor(img, cv2.COLOR_BGRA2RGBA)
    blender_image = bpy.data.images.new("Image", width=rgb_image.shape[1], height=rgb_image.shape[0])
    pixels = np.flip(rgb_image.flatten())
    blender_image.pixels.foreach_set(pixels)
    blender_image.update()
    return blender_image

def createTempOutputSettings(newFilename="render.png", newFormat="PNG"):
    newFilepath = os.path.join(bpy.app.tempdir, newFilename)

    render = bpy.context.scene.render
    settings = render.image_settings

    # Blender 5.0+ splits the output into media_type (IMAGE / MULTI_LAYER_IMAGE / VIDEO)
    # and file_format; while media_type is VIDEO, file_format only accepts FFMPEG.
    oldFormat = (getattr(settings, "media_type", None), settings.file_format)
    oldFilepath = render.filepath

    render.filepath = newFilepath
    if oldFormat[0] is not None:
        settings.media_type = "IMAGE"
    settings.file_format = newFormat

    return oldFilepath, oldFormat, newFilepath, newFormat

def restoreOldOutputSettings(oldFilepath, oldFormat):
    render = bpy.context.scene.render
    settings = render.image_settings
    oldMediaType, oldFileFormat = oldFormat

    render.filepath = oldFilepath
    if oldMediaType is not None:
        settings.media_type = oldMediaType
    settings.file_format = oldFileFormat

def renderFrame(depthPass=False, engine="BLENDER_EEVEE"):
    # The temp render only feeds the ML models, which need a clean image rather than
    # a path-traced one: EEVEE renders it about 4x faster than Cycles (1.0 s vs 4.2 s
    # on Metal at 1080p). Pass engine=None to keep the scene's own engine.
    render = bpy.context.scene.render
    oldEngine = render.engine
    oldFilepath, oldFormat, newFilepath, newFormat = createTempOutputSettings()
    depthState = None
    try:
        if engine is not None:
            render.engine = engine
        if (depthPass == True):
            depthState = setupDepthPass()
        bpy.ops.render.render(write_still=True)
    finally:
        if depthState is not None:
            restoreDepthPass(depthState)
        render.engine = oldEngine
        restoreOldOutputSettings(oldFilepath, oldFormat)
    # With depthPass, the depth map is what the compositor writes to newFilepath.
    return newFilepath

# https://www.saifkhichi.com/blog/blender-depth-map-surface-normals
def getDepthPassAlt():
    """Obtains depth map from Blender render.
    :return: The depth map of the rendered camera view as a numpy array of size (H,W).
    """
    z = bpy.data.images['Viewer Node']
    w, h = z.size
    dmap = np.array(z.pixels[:], dtype=np.float32) # convert to numpy array
    dmap = np.reshape(dmap, (h, w, 4))[:,:,0]
    dmap = np.rot90(dmap, k=2)
    dmap = np.fliplr(dmap)
    return dmap

DEPTH_PASS_RANGE = 12.5 # metres from the camera that fade from white to black
DEPTH_VIEW_SETTINGS = {"view_transform": "Standard", "look": "None", "exposure": 0.0, "gamma": 1.0, "use_curve_mapping": False}

# https://blender.stackexchange.com/questions/2170/how-to-access-render-result-pixels-from-python-script/23309#23309
# https://blender.stackexchange.com/questions/56967/how-to-get-depth-data-using-python-api
def setupDepthPass():
    """Makes the next render write a depth map instead of the image (Blender 5.0+ compositor).

    The scene's compositor is swapped for a temporary node group, Render Layers Depth ->
    Map Range -> Group Output, rather than edited, so the scene's own nodes are left
    alone. Depth runs from white at the camera to black at DEPTH_PASS_RANGE and beyond,
    the same curve as the old Map Value (size 0.08) + Invert setup. The image is saved
    with the Standard view transform, so the scene's look (AgX, Filmic, exposure) doesn't
    bend the depth curve. Returns the state that restoreDepthPass() puts back.
    """
    scene = bpy.context.scene
    viewLayer = bpy.context.view_layer
    imageSettings = scene.render.image_settings

    state = {
        "compositing_node_group": scene.compositing_node_group,
        "use_compositing": scene.render.use_compositing,
        "view_layer": viewLayer,
        "use_pass_z": viewLayer.use_pass_z,
        "color_management": imageSettings.color_management,
        "view_settings": {k: getattr(imageSettings.view_settings, k) for k in DEPTH_VIEW_SETTINGS},
        "tree": None,
    }

    viewLayer.use_pass_z = True

    tree = bpy.data.node_groups.new("Latk Depth Pass", "CompositorNodeTree")
    state["tree"] = tree
    tree.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")

    rl = tree.nodes.new("CompositorNodeRLayers")
    rl.scene = scene
    rl.layer = viewLayer.name

    depthMap = tree.nodes.new("ShaderNodeMapRange")
    depthMap.clamp = True
    depthMap.inputs["From Min"].default_value = 0.0
    depthMap.inputs["From Max"].default_value = DEPTH_PASS_RANGE
    depthMap.inputs["To Min"].default_value = 1.0
    depthMap.inputs["To Max"].default_value = 0.0

    output = tree.nodes.new("NodeGroupOutput")
    output.is_active_output = True

    tree.links.new(rl.outputs["Depth"], depthMap.inputs["Value"])
    tree.links.new(depthMap.outputs["Result"], output.inputs["Image"])

    scene.compositing_node_group = tree
    scene.render.use_compositing = True

    imageSettings.color_management = "OVERRIDE"
    for k, v in DEPTH_VIEW_SETTINGS.items():
        setattr(imageSettings.view_settings, k, v)

    return state

def restoreDepthPass(state):
    scene = bpy.context.scene
    scene.compositing_node_group = state["compositing_node_group"]
    scene.render.use_compositing = state["use_compositing"]
    imageSettings = scene.render.image_settings
    for k, v in state["view_settings"].items():
        setattr(imageSettings.view_settings, k, v)
    imageSettings.color_management = state["color_management"]
    state["view_layer"].use_pass_z = state["use_pass_z"]
    if state["tree"] is not None:
        bpy.data.node_groups.remove(state["tree"])

def renderToCv(depthPass=False):
    image_path = renderFrame(depthPass)
    image = cv2.imread(image_path)
    return cv2.cvtColor(image, cv2.COLOR_RGB2BGR)

def renderToNp(depthPass=False):
    image_path = renderFrame(depthPass)
    width = bpy.context.scene.render.resolution_x
    height = bpy.context.scene.render.resolution_y

    image = bpy.data.images.load(image_path)
    image_array = np.array(image.pixels[:])
    image_array = image_array.reshape((height, width, 4))
    image_array = np.flipud(image_array)
    image_array = image_array[:, :, :3]
    return image_array.astype(np.float32)

# ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~
def loadModel003(name):
    latk_settings = bpy.context.scene.latk_settings
    returns = modelSelector003(name, latk_settings.Operation1)
    return returns

def loadModel004(name):
    latk_settings = bpy.context.scene.latk_settings
   
    returns1 = modelSelector004(name, latk_settings.ModelStyle1)
    returns2 = modelSelector004(name, latk_settings.ModelStyle2)

    return returns1, returns2

def modelSelector003(name, modelName):
    latk_settings = bpy.context.scene.latk_settings

    modelName = modelName.lower()
    latk_settings.dims = int(modelName.split("_")[0])
    fp16Path = os.path.join("model", modelName + "_fp16.pth")
    if os.path.exists(getModelPath(name, fp16Path)):
        return Vox2Vox_PyTorch(name, fp16Path)
    return Vox2Vox_PyTorch(name, os.path.join("model", modelName + ".pth"))

def modelSelector004(name, modelName):
    modelName = modelName.lower()
    latk_settings = bpy.context.scene.latk_settings

    if (bpy.context.preferences.addons[name].preferences.Backend.lower() == "pytorch"):
        if (modelName == "anime"):
            return Informative_Drawings_PyTorch(name, os.path.join("checkpoints", "anime_style_netG_A_latest.pth"))
        elif (modelName == "contour"):
            return Informative_Drawings_PyTorch(name, os.path.join("checkpoints", "contour_style_netG_A_latest.pth"))
        elif (modelName == "opensketch"):
            return Informative_Drawings_PyTorch(name, os.path.join("checkpoints", "opensketch_style_netG_A_latest.pth"))
        elif (modelName == "pxp_001"):
            return Pix2Pix_PyTorch(name, os.path.join("checkpoints", "pix2pix002-001_60_net_G.pth"))
        elif (modelName == "pxp_002"):
            return Pix2Pix_PyTorch(name, os.path.join("checkpoints", "pix2pix002-002_60_net_G.pth"))
        elif (modelName == "pxp_003"):
            return Pix2Pix_PyTorch(name, os.path.join("checkpoints", "pix2pix002-003_60_net_G.pth"))
        elif (modelName == "pxp_004"):
            return Pix2Pix_PyTorch(name, os.path.join("checkpoints", "pix2pix002-004_60_net_G.pth"))
        else:
            return None
    elif (bpy.context.preferences.addons[name].preferences.Backend.lower() == "onnx"):
        if (modelName == "anime"):
            return Informative_Drawings_Onnx(name, os.path.join("onnx", "anime_style_512x512.onnx"))
        elif (modelName == "contour"):
            return Informative_Drawings_Onnx(name, os.path.join("onnx", "contour_style_512x512.onnx"))
        elif (modelName == "opensketch"):
            return Informative_Drawings_Onnx(name, os.path.join("onnx", "opensketch_style_512x512.onnx"))
        elif (modelName == "pxp_001"):
            return Pix2Pix_Onnx(name, os.path.join("onnx", "pix2pix004-002_140_net_G_simplified.onnx"))
        elif (modelName == "pxp_002"):
            return Pix2Pix_Onnx(name, os.path.join("onnx", "pix2pix003-002_140_net_G_simplified.onnx"))
        elif (modelName == "pxp_003"):
            return Pix2Pix_Onnx(name, os.path.join("onnx", "neuralcontours_140_net_G_simplified.onnx"))
        elif (modelName == "pxp_004"):
            return Pix2Pix_Onnx(name, os.path.join("onnx", "neuralcontours_140_net_G_simplified.onnx"))
        else:
            return None

def doInference003(name, net, verts, dims=256):
    latk_settings = bpy.context.scene.latk_settings

    origin, scale = getBinvoxTransform(verts, dims=dims)

    bv = vertsToBinvox(verts, dims, doFilter=latk_settings.do_filter)

    if (latk_settings.do_write_input == True):
        writeTempBinvox(bv.data, dims, url="input.binvox")

    fake_B = net.detect(bv.data)

    if (latk_settings.do_write_input == True):
        writeTempBinvox(fake_B, dims=dims, url="output.binvox")

    voxel_out = np.rint(fake_B).astype(np.uint8).reshape((dims, dims, dims))
    verts_np = np.argwhere(voxel_out).astype(np.float64).reshape(-1, 3)[:, [1, 2, 0]]
    # the model returns the volume with y and z swapped relative to what it was fed,
    # so put the axes back before mapping the voxel indices into the source's space
    verts_np = origin + verts_np * scale
    verts = [Vector(v) for v in verts_np]

    return verts

# https://blender.stackexchange.com/questions/262742/python-bpy-2-8-render-directly-to-matrix-array
# https://blender.stackexchange.com/questions/2170/how-to-access-render-result-pixels-from-python-script/3054#3054
def doInference004(name, net1, net2=None):
    latk_settings = bpy.context.scene.latk_settings

    img_np = None
    img_cv = None
    if (latk_settings.SourceImage.lower() == "depth"):
        img_np = renderToNp(depthPass=True) # inference expects np array
        img_temp = renderToNp()
        img_cv = npToCv(img_temp) # cv converted image used for color pixels later
    else:
        img_np = renderToNp() # inference expects np array
        img_cv = npToCv(img_np) # cv converted image used for color pixels later

    result = net1.detect(img_np)

    if (net2 != None):
        net1name = latk_settings.ModelStyle1.lower()
        if (bpy.context.preferences.addons[name].preferences.Backend.lower() == "pytorch" and (net1name == "anime" or net1name == "contour" or net1name == "opensketch")):
            outputUrl = os.path.join(bpy.app.tempdir, "intermediate.png")
            cv2.imwrite(outputUrl, result)
            result = cv2.imread(outputUrl)
        result = net2.detect(result)

    outputUrl = os.path.join(bpy.app.tempdir, "output.png")
    cv2.imwrite(outputUrl, result)

    im0 = cv2.imread(outputUrl)
    im0 = cv2.bitwise_not(im0) # invert
    imWidth = len(im0[0])
    imHeight = len(im0)
    im = (im0[:,:,0] > latk_settings.lineThreshold).astype(np.uint8)
    im = skeletonize(im).astype(np.uint8)
    polys = from_numpy(im, latk_settings.csize, latk_settings.maxIter)

    laFrame = latk.LatkFrame(frame_number=bpy.context.scene.frame_current)

    scene = bpy.context.scene
    camera = bpy.context.scene.camera

    frame = camera.data.view_frame(scene=bpy.context.scene)
    topRight = frame[0]
    bottomRight = frame[1]
    bottomLeft = frame[2]
    topLeft = frame[3]

    resolutionX = int(bpy.context.scene.render.resolution_x * (bpy.context.scene.render.resolution_percentage / 100))
    resolutionY = int(bpy.context.scene.render.resolution_y * (bpy.context.scene.render.resolution_percentage / 100))
    xRange = np.linspace(topLeft[0], topRight[0], resolutionX)
    yRange = np.linspace(topLeft[1], bottomLeft[1], resolutionY)

    originalStrokes = []
    originalStrokeColors = []
    separatedStrokes = []
    separatedStrokeColors = []

    # raycasting needs cursor at world origin
    origCursorLocation = bpy.context.scene.cursor.location.copy()
    bpy.context.scene.cursor.location = (0.0, 0.0, 0.0)
    
    for target in bpy.data.objects:
        if target.type == "MESH":
            matrixWorld = target.matrix_world
            matrixWorldInverted = matrixWorld.inverted()
            origin = matrixWorldInverted @ camera.matrix_world.translation

            for stroke in polys:
                newStroke = []
                newStrokeColor = []
                for point in stroke:
                    rgbPixel = img_cv[point[1]][point[0]]
                    rgbPixel2 = (rgbPixel[2], rgbPixel[1], rgbPixel[0], 1)

                    xPos = remap(point[0], 0, resolutionX, xRange.min(), xRange.max())
                    yPos = remap(point[1], 0, resolutionY, yRange.max(), yRange.min())
                   
                    pixelVector = Vector((xPos, yPos, topLeft[2]))
                    pixelVector.rotate(camera.matrix_world.to_quaternion())
                    destination = matrixWorldInverted @ (pixelVector + camera.matrix_world.translation) 
                    direction = (destination - origin).normalized()
                    hit, location, norm, face = target.ray_cast(origin, direction)

                    if hit:
                        location = target.matrix_world @ location
                        co = (location.x, location.y, location.z)
                        newStroke.append(co)
                        newStrokeColor.append(rgbPixel2)

                if (len(newStroke) > 1):
                    originalStrokes.append(newStroke)
                    originalStrokeColors.append(newStrokeColor)

    for i in range(0, len(originalStrokes)):
        separatedTempStrokes, separatedTempStrokeColors = separatePointsByDistance(originalStrokes[i], originalStrokeColors[i], latk_settings.distThreshold)

        for j in range(0, len(separatedTempStrokes)):
            separatedStrokes.append(separatedTempStrokes[j])
            separatedStrokeColors.append(separatedTempStrokeColors[j])

    for i in range(0, len(separatedStrokes)):
        laPoints = []
        for j in range(0, len(separatedStrokes[i])):
            laPoint = latk.LatkPoint(separatedStrokes[i][j])
            laPoint.vertex_color = separatedStrokeColors[i][j]
            laPoints.append(laPoint)

        if (len(laPoints) > 1):
            laFrame.strokes.append(latk.LatkStroke(laPoints))

    bpy.context.scene.cursor.location = origCursorLocation
    return laFrame

# ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~ ~


def doVoxelOpCore(name, context, allFrames=False):
    latk_settings = context.scene.latk_settings

    dims = None
    
    op1 = latk_settings.Operation1.lower() 
    op2 = latk_settings.Operation2.lower() 
    op3 = latk_settings.Operation3.lower() 

    net1 = None
    obj = ss()
    if not obj or obj.type != 'MESH':
        raise ValueError("Select a mesh object before running 003 inference.")
    if (op1 != "none"):
        net1 = loadModel003(name)
        dims = latk_settings.dims

    la = latk.Latk(init=False)
    gp = fromLatkToGp(la, resizeTimeline = False)

    # Get Edges draws twice into the one GP object made above: the edge points
    # of the unmodified object, then the whole cloud as if it were off. Each
    # pass gets a layer of its own, and only the full pass runs Operation 1.
    if (op2 == "get_edges"):
        getActiveLayer().name = "full"
        getActiveGp().data.layers.new("edges")

    start = bpy.context.scene.frame_current
    end = start + 1
    if (allFrames == True):
        start, end = getStartEnd()
    #if (op1 != "none"):
        #start = start - 1

    for i in range(start, end):
        goToFrame(i)

        #s(obj)
        #bpy.context.view_layer.objects.active = obj
        #bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        #bpy.ops.object.origin_set(type='ORIGIN_GEOMETRY')

        #verts, colors = getVertsAndColors(target=obj, useWorldSpace=False, useColors=True, useBmesh=False)
        verts, colors = getVertices(obj, getColors=True, worldSpace=False)
        #verts = getVertices(obj)
        faces = getFaces(obj) if (op3 in ("contour_gen", "skel_gen")) else None
        matrix_world = obj.matrix_world
        
        #bounds = obj.dimensions
        verts_np = np.array(verts)
        seqMin = min(0.0, np.min(verts_np))
        seqMax = max(1.0, np.max(verts_np))
        seqAbs = abs(seqMax - seqMin)

        # Each pass is (layer, verts, colors, infer) and runs the stages below
        # once. A None layer leaves the active one alone; infer says whether
        # Operation 1 applies to it.
        passes = [(None, verts, colors, True)]

        if (op2 == "get_edges"):
            passes = [("full", verts, colors, True)]
            vertsEdges = np.array(differenceEigenvalues(verts))
            if (len(vertsEdges) == 0):
                # A smooth shape has no edges to find at this threshold. Skip
                # the edges pass instead of handing the stages below an empty
                # cloud, which they have nothing to do but crash on -- the full
                # pass still draws every point.
                print("Get Edges found nothing at threshold " +
                      str(round(latk_settings.edges_thresh, 4)) +
                      ", drawing only the full pass of " + str(len(verts)) +
                      " points. Raise Edges k_n or lower Edges thresh.")
            else:
                # The edges pass skips inference: it outlines the object as it
                # is, so the model only has to run once, on the full pass.
                passes.insert(0, ("edges", vertsEdges, transferVertexColors(verts, colors, vertsEdges), False))

        for layerName, verts, colors, infer in passes:
            if (layerName):
                setActiveLayer(layerName)

            if (op1 != "none" and infer):
                if not net1:
                    net1 = loadModel003(name)
                    dims = latk_settings.dims

                avgPosOrig = None
                if (latk_settings.do_recenter == True):
                    avgPosOrig = getAveragePosition(verts)

                vertsOrig = np.array(verts) #.copy()
                verts = doInference003(name, net1, verts, dims)

                if (latk_settings.do_recenter == True):
                    avgPosNew = getAveragePosition(verts)
                    diffPos = np.array(avgPosOrig - avgPosNew)
                    verts_np = np.array(verts, dtype=np.float64) + diffPos
                    verts = [Vector(v) for v in verts_np]

                colors = transferVertexColors(vertsOrig, colors, verts)

            #gp = None

            if (op3 == "stroke_gen"):
                strokeGen(verts, colors, matrix_world=matrix_world, radius=seqAbs * latk_settings.strokegen_radius, minPointsCount=latk_settings.strokegen_minPointsCount) #, origin=obj.location) #limitPalette=context.scene.latk_settings.paletteLimit)
            elif (op3 == "neural_gas"):
                neuralGasGen(np.array(verts), colors, matrix_world=matrix_world, max_neurons=latk_settings.gas_max_neurons, max_iter=latk_settings.gas_max_iter, max_age=latk_settings.gas_max_age, l=latk_settings.gas_max_L)
            elif (op3 == "neural_gas2"):
                neuralGasGen2(np.array(verts), colors, matrix_world=matrix_world, max_neurons=latk_settings.gas_max_neurons, max_iter=latk_settings.gas_max_iter, max_age=latk_settings.gas_max_age, l=latk_settings.gas_max_L, radius=seqAbs * latk_settings.strokegen_radius, minPointsCount=latk_settings.strokegen_minPointsCount)
            elif (op3 == "neural_gas3"):
                neuralGasGen3(np.array(verts), colors, matrix_world=matrix_world, max_neurons=latk_settings.gas_max_neurons, max_iter=latk_settings.gas_max_iter, max_age=latk_settings.gas_max_age, l=latk_settings.gas_max_L, radius=seqAbs * latk_settings.strokegen_radius, minPointsCount=latk_settings.strokegen_minPointsCount)
            elif (op3 == "contour_gen"): #and op1 == "none"):
                contourGen(verts, faces, matrix_world=matrix_world)
            elif (op3 == "skel_gen"): #and op1 == "none"):
                skelGen(verts, faces, matrix_world=matrix_world)

    if (latk_settings.do_modifiers == True):
        gp = getActiveGp()
        
        gp.modifiers.new(name="Simplify", type='GREASE_PENCIL_SIMPLIFY')
        gp.modifiers["Simplify"].mode = "MERGE"
        gp.modifiers["Simplify"].distance = latk_settings.strokegen_radius

        gp.modifiers.new(name="Subdivide", type='GREASE_PENCIL_SUBDIV')

        gp.modifiers.new(name="Smooth", type='GREASE_PENCIL_SMOOTH')
        gp.modifiers["Smooth"].use_keep_shape = True
