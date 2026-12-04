import * as THREE from "three";
export type ArchitecturalGlazing="clear"|"tinted"|"frosted";
/** Thin architectural dielectric. No transmission buffer, extra camera, ray
 * tracing or fabricated thickness. Reflection strength rises at grazing angles;
 * view-angle opacity helps the reflection remain visible on transparent panes. */
export function createArchitecturalGlass(finish:ArchitecturalGlazing="clear"){
 const frosted=finish==="frosted",tinted=finish==="tinted";
 const material=new THREE.MeshPhysicalMaterial({
  color:tinted?0x526e78:frosted?0xe1e7e5:0xe2f0ed,
  metalness:0,roughness:frosted?.85:tinted?.12:.065,ior:1.52,
  specularIntensity:1,envMapIntensity:frosted?.85:1.5,
  transparent:true,opacity:frosted?.82:tinted?.48:.18,
  depthWrite:false,side:THREE.DoubleSide,forceSinglePass:true,
  transmission:0
 });
 material.name="Architectural glazing · "+finish;
 material.userData.architecturalGlazing=finish;
 material.onBeforeCompile=shader=>{
  // Three's physically based shader already calculates dielectric reflections.
  // Adjust only the blend alpha, not the lighting or geometry. No new sampler.
  shader.fragmentShader=shader.fragmentShader.replace("#include <opaque_fragment>",`
   float glazingFacing = clamp(abs(dot(normal, normalize(vViewPosition))), 0.0, 1.0);
   float glazingGrazing = pow(1.0 - glazingFacing, 5.0);
   diffuseColor.a = clamp(diffuseColor.a + (1.0 - diffuseColor.a) * 0.62 * glazingGrazing, 0.0, 0.97);
   #include <opaque_fragment>
  `);
 };
 material.customProgramCacheKey=()=>"architectural-glazing-fresnel-v1";
 return material;
}
