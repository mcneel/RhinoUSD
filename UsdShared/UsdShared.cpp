#include "stdafx.h"
#include "iostream"
#include <fstream>
#include "UsdPacket.h"

#include "UsdShared.h"
#include "ON_Helpers.h"

using namespace pxr;

ON_wString UsdShared::PathWithoutExtension(const ON_wString& fullFileName)
{
  // I didn't see an obvious ON_FileSystemPath way to do this.
  //todo: add typical checks
  return fullFileName.SubString(0, fullFileName.ReverseFind('.'));
}

bool UsdShared::IsAcceptableUsdCharacter(wchar_t c)
{
  if (ON_wString::IsDecimalDigit(c))
    return true;
  if (L'_' == c)
    return true;
  if ((c >= L'a' && c <= L'z') || (c >= L'A' && c <= L'Z'))
    return true;
  return false;
}

ON_wString UsdShared::RhinoLayerNameToUsd(const ON_wString& rhLayerName, const ON_wString& defaultName)
{
  if (rhLayerName.Length() < 1)
    return defaultName;

  ON_wString rc;
  wchar_t c = rhLayerName[0];
  if (ON_wString::IsDecimalDigit(c))
    rc += ON_wString::Underscore;

  for (int i = 0; i < rhLayerName.Length(); i++)
  {
    c = rhLayerName[i];
    if (IsAcceptableUsdCharacter(c))
      rc += c;
    else
      rc += ON_wString::Underscore;
  }

  return rc;
}

void UsdShared::SetUsdLayersAsXformable(const std::vector<ON_wString>& layerNames, UsdStageRefPtr stage)
{
  
  ON_wString path;
  for (ON_wString name : layerNames)
  {
    // make sure the layer is activated
    path = path + L"/" + name;
    std::string stdStrPath = ON_Helpers::ON_wString_to_StdString(path);
    pxr::UsdPrim existingPrim = stage->GetPrimAtPath(pxr::SdfPath(stdStrPath));
    
    try
    {
      if (!existingPrim)
      {
          if (!existingPrim.IsActive())
          {
              existingPrim.ClearActive();
          }
      }
    }
    catch (...)
    {
//      ON_DEBUG("Null Prim in Export USD, throwing on prim.IsActive()");
      // RhinoApp().Print(L"MESSAGE\n");
      // C Sykes : Above codes function is unknown.
      // NOTE : I don't think this exception matters.
    }

    //std::cout << "layer: " << stdStrPath << std::endl; //debug
		pxr::UsdGeomXform nextLayerXform = pxr::UsdGeomXform::Define(stage, pxr::SdfPath(stdStrPath));
  }
}

bool UsdShared::IsValidUsdObject(ON::object_type type)
{
  switch (type)
  {
      // No current fallback or just not a good option
    case ON::object_type::unknown_object_type:
    case ON::object_type::point_object: // TODO : Support
    case ON::object_type::pointset_object:
    case ON::object_type::layer_object:
    case ON::object_type::material_object:
    case ON::object_type::light_object: // TODO : Support
    case ON::object_type::annotation_object:
    case ON::object_type::instance_definition: // TODO : Support
    case ON::object_type::text_dot:
    case ON::object_type::grip_object:
    case ON::object_type::detail_object:
    case ON::object_type::hatch_object: // TODO : Support
    case ON::object_type::morph_control_object:
    case ON::object_type::loop_object:
    case ON::object_type::brepvertex_filter:
    case ON::object_type::polysrf_filter:
    case ON::object_type::edge_filter:
    case ON::object_type::polyedge_filter:
    case ON::object_type::meshvertex_filter:
    case ON::object_type::meshedge_filter:
    case ON::object_type::meshface_filter:
    case ON::object_type::meshcomponent_reference:
    case ON::object_type::cage_object:
    case ON::object_type::phantom_object:
    case ON::object_type::clipplane_object:
      return false;
      
    default:
      return true;
  }
}

ON::object_type UsdShared::GetTypeFromObject(const CRhinoObject* obj)
{
  switch (obj->ObjectType())
  {
    // Supported Objects
    case ON::object_type::curve_object:
    case ON::object_type::instance_reference:
      return  obj->ObjectType();
      break;

    /* TODO : Support natively
    case ON::object_type::point_object:
      type = ON::object_type::point_object;
      break;
    case ON::object_type::surface_object:
      if (usdOptions.ForceMeshes)
        type = ON::object_type::mesh_object;
      else
        type = ON::object_type::surface_object;
      break;
    case ON::object_type::brep_object:
      if (usdOptions.ForceMeshes)
        type = ON::object_type::mesh_object;
      else
        type = ON::object_type::brep_object;
      break;
    case ON::object_type::subd_object:
      if (usdOptions.ForceMeshes)
        type = ON::object_type::mesh_object;
      else
        type = ON::object_type::subd_object;
      break;
    */
      
    default:
      return ON::object_type::mesh_object;
  }
}

int UsdShared::TextureMappingChannel(const ON_Texture& texture)
{
  // Mapping channel is always strictly positive (zero is sometimes used as the default but it should be one).
  return texture.m_mapping_channel_id < 1 ? 1 : (int)texture.m_mapping_channel_id;
}

void UsdShared::SetTextureCoordinatesOnMesh(const CRhinoObject& obj, ON_Mesh* pMesh, const CRhinoDoc* doc, const std::set<int>& textureMappingChannels, std::map<int, ON_TextureCoordinates>& tcs)
{
  // instead of int as the map key use ON_UUID as a string: ON_UuidToString() and ON_UuidFromString()
  // Jussi: Pass int the default renderer guid
  const ON_MappingRef* pMR = obj.Attributes().m_rendering_attributes.MappingRef(RhinoApp().GetDefaultRenderApp());

  const int count = pMR == nullptr ? 0 : pMR->m_mapping_channels.Count();

  // Surface parameter mapping cannot create a seam, so it doesn't change the mesh vertices
  // and SetTextureCoordinates doesn't need to be called for it.
  auto setSurfaceParameterCoordinates = [pMesh, &tcs](int mappingChannel)
  {
    // No lazy evaluation: previously cached values might be out-of-date
    const ON_TextureCoordinates* pTCs = pMesh->SetCachedTextureCoordinatesEx(ON_TextureMapping::SurfaceParameterTextureMapping, &ON_Xform::IdentityTransformation, false, true);
    // Store a copy of the cached texture coordinate set. Original set gets destroyed if ON_Mesh::m_TC array needs to be reallocated.
    if (nullptr != pTCs)
      tcs[mappingChannel] = *pTCs;
  };

  if (count == 0)
  {
    setSurfaceParameterCoordinates(1);
  }
  else
  {
    // SetTextureCoordinates is obsolete but still needs to be called 
    // before calling SetCachedTextureCoordinatesEx 
    // because it will create all the necessary vertices on the mesh
    // that are needed to properly apply the texture coordinates.
    for (int i = 0; i < count; i++)
    {
      const ON_MappingChannel& mc = pMR->m_mapping_channels[i];
      // mapping_id is what we can use to find the 
      int txMpIdx = doc->m_texture_mapping_table.FindTextureMapping(mc.m_mapping_id);
      if (txMpIdx != -1)
      {
        const ON_TextureMapping& mapping = doc->m_texture_mapping_table[txMpIdx];
        const ON_Xform local_xform = mc.m_object_xform;
        //side effect: changes the mesh vertices
        pMesh->SetTextureCoordinates(mapping, &local_xform);
      }
    }
    for (int i = 0; i < count; i++)
    {
      const ON_MappingChannel& mc = pMR->m_mapping_channels[i];
      int txMpIdx = doc->m_texture_mapping_table.FindTextureMapping(mc.m_mapping_id);
      if (txMpIdx != -1)
      {
        const ON_TextureMapping& mapping = doc->m_texture_mapping_table[txMpIdx];
        const ON_Xform local_xform = mc.m_object_xform;
        // Jussi: No lazy evaluaion: previously cached values might be out-of-date
        const ON_TextureCoordinates* pTCs = pMesh->SetCachedTextureCoordinatesEx(mapping, &local_xform, false, true);
        ASSERT(pTCs != nullptr && pTCs->m_T.Count() == pMesh->VertexCount());
        //ON_wString uuidStr;
        //ON_UuidToString(/*mc.m_mapping_id*/mapping.Id(), uuidStr);
        //tcs[uuidStr] = pTCs;
        // Store a copy of the cached texture coordinate set. Original set gets destroyed if ON_Mesh::m_TC array needs to be reallocated.
        if (nullptr != pTCs)
          tcs[mc.m_mapping_channel_id] = *pTCs;
      }
    }
  }

  // A texture whose mapping channel the object has no mapping for uses mapping channel 1 instead, or
  // surface parameter mapping if there is no channel 1 either (see ON_Texture::m_mapping_channel_id).
  // Store those coordinates under the texture's own channel: that is the primvar its material reads.
  for (const int mappingChannel : textureMappingChannels)
  {
    // Built-in channels such as WCS, screen and environment mapping are projections, not object mappings.
    if ((unsigned int)mappingChannel >= (unsigned int)ON_Texture::MAPPING_CHANNEL::screen_based_channel)
      continue;

    if (tcs.find(mappingChannel) != tcs.end())
      continue;

    const auto channel1 = tcs.find(1);
    if (channel1 != tcs.end())
      tcs[mappingChannel] = channel1->second;
    else
      setSurfaceParameterCoordinates(mappingChannel);
  }
}

static void SetBoundingBox(UsdGeomBoundable& boundable, ON_Geometry& obj)
{
  VtVec3fArray extents(2);
  ON_BoundingBox bbox = obj.BoundingBox();
  extents[0].Set((float)bbox.m_min.x, (float)bbox.m_min.y, (float)bbox.m_min.z);
  extents[1].Set((float)bbox.m_max.x, (float)bbox.m_max.y, (float)bbox.m_max.z);
  boundable.GetExtentAttr().Set(extents);
}

void UsdShared::GetValidMaterialName(ON_wString& materialName)
{
  materialName.Replace(L' ', L'_');
}
