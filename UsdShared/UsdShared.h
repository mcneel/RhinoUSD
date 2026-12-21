#pragma once
#include "stdafx.h"
#include "UsdPacket.h"
#include <map>
#include <set>

class ON_wString;
class ON_Mesh;

using namespace pxr;

namespace UsdShared
{
  ON_wString PathWithoutExtension(const ON_wString& fullFileName);
  bool IsAcceptableUsdCharacter(wchar_t c);
  ON_wString RhinoLayerNameToUsd(const ON_wString& rhLayerName, const ON_wString& defaultName = L"Default");
  void SetUsdLayersAsXformable(const std::vector<ON_wString>& layerNames, UsdStageRefPtr stage);
  bool IsValidUsdObject(ON::object_type type);
  ON::object_type GetTypeFromObject(const CRhinoObject* obj);
  void AddUserDataToPrim(const std::shared_ptr<UsdPacket> packet, pxr::UsdPrim* prim);
  // Mapping channel whose texture coordinates the texture uses. Channel 0 is a deprecated alias of channel 1.
  int TextureMappingChannel(const ON_Texture& texture);
  // Gets texture coordinates for the object's mapping channels, and for each channel in textureMappingChannels
  // that the object has no mapping for.
  void SetTextureCoordinatesOnMesh(const CRhinoObject& obj, ON_Mesh* pMesh, const CRhinoDoc* doc, const std::set<int>& textureMappingChannels, std::map<int, ON_TextureCoordinates>& tcs);
  void GetValidMaterialName(ON_wString& materialName);
}
