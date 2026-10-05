# (id, attribute, clean image, expected_meets, guideline criterion text from the portal page)
L="Our photography is bright and natural, depicting well-lit scenes. We minimize dark shadows and maximize natural light to create images that are easy to see and understand. No filters; only true, authentic lighting. Do not force contrast or use harsh, unnatural lighting."
F="Photos should be framed and positioned to follow a 2x grid: divide the space in divisions of two and align the image to the grid. Avoid images that are unbalanced or lack a sense of alignment."
FP="Establish a clear focal point in the photo. Framing, lighting, camera focus and color all help create a focal point that captures attention. Do not use images with no clear focal point."
P="We meet customers at eye level. Odd or extreme angles that distort proportions muddy the story and are not allowed. Wide-angle shots must have a clear focal point and no distortion. Aerial photos must be shot directly above the subject, without additional strong angles."
D="Photos show crisp detail and focus. A little background blur is acceptable, but all elements should be readable and recognizable. Do not use awkward shallow depth of field or heavy background blur."
S1="The setting around human subjects should be open, easy to understand and bright and airy. Do not feature environments with unnecessary clutter or a crowded feel."
S2="Use thoughtful, simple details that add to the story. Do not use photos with unrelated details or complex styling."
C1="Photos should incorporate the brand color palette (midnight navy, atlantic teal, parakeet yellow-green, oat/linen neutrals) subtly and deliberately. Do not use images with noticeably off-brand or overly saturated colors."
CB1="Use color as a hierarchy element to create dimension, contrast and a focal point. Do not oversimplify the color palette; contrast adds energy and dimension."
CB2="Create pleasing color combinations with harmony, balance and unity; limit the number of colors. Do not use clashing or too many colors or jarring combinations."
E1="Color edits must look natural given the lighting of the image. Do not force an unnatural application of a brand color."
E2="After color editing, subtle details like fabric, texture and dimension must remain visible. Do not let opaque color overpower the details of the image."
E3="Color edits must be clean. Do not leave remnants of old colors or messy mask lines around edges."
IL="Photography must never have overlays of illustration or interact directly with illustrated elements."
AI="For public-facing photography, retouching must be minimal (recoloring clothing, removing non-essential objects). Do not add or modify human anatomy, poses or expressions, or make unrealistic or physically impossible changes to the surroundings. No obviously artificial or distracting results."
T=[
("light_do1","lighting","il-std-ph-6",True,L),("light_dont1","lighting","il-std-ph-7",False,L),
("light_do2","lighting","il-std-ph-8",True,L),("light_dont2","lighting","il-std-ph-9",False,L),
("frame_do","framing","il-std-ph-10",True,F),("frame_dont","framing","il-std-ph-11",False,F),
("focal_do","focal_point","il-std-ph-12",True,FP),("focal_dont","focal_point","il-std-ph-13",False,FP),
("persp_do1","perspective","il-std-ph-14",True,P),("persp_dont1","perspective","il-std-ph-15",False,P),
("persp_do2","perspective","il-std-ph-16",True,P),("persp_dont2","perspective","il-std-ph-17",False,P),
("persp_do3","perspective","il-std-ph-18",True,P),("persp_dont3","perspective","il-std-ph-19",False,P),
("dof_do","depth_of_field","il-std-ph-20",True,D),("dof_dont","depth_of_field","il-std-ph-21",False,D),
("clutter_do","clutter","il-std-ph-24",True,S1),("clutter_dont","clutter","il-std-ph-25",False,S1),
("detail_do","simple_details","il-std-ph-26",True,S2),("detail_dont","simple_details","il-std-ph-27",False,S2),
("pal_do","brand_palette","il-std-ph_color-Do-new",True,C1),("pal_dont","brand_palette","il-std-ph-Colornew",False,C1),
("cbal1_do","color_hierarchy","il-std-ph-Do1new",True,CB1),("cbal1_dont","color_hierarchy","il-std-ph-Dont1new",False,CB1),
("cbal2_do","color_harmony","il-std-ph-Do2new",True,CB2),("cbal2_dont","color_harmony","il-std-ph-Dont2new",False,CB2),
("edit1_do","edit_naturalness","il-std-ph-EditingDo1",True,E1),("edit1_dont","edit_naturalness","il-std-ph-EditingDont1-new",False,E1),
("edit2_do","edit_detail_kept","il-std-ph-EditingDo2-new",True,E2),("edit2_dont","edit_detail_kept","il-std-ph-EditingDont2",False,E2),
("edit3_do","edit_clean_masks","il-std-ph-EditingDo3",True,E3),("edit3_dont","edit_clean_masks","il-std-ph-EditingDont3",False,E3),
("illus_do","photo_illustration_mix","il-std-ph-37",True,IL),("illus_dont","photo_illustration_mix","il-std-ph-38",False,IL),
("ai_yoga_do","retouch_ai","webimage-il-std-ph-YogaDo",True,AI),("ai_yoga_dont","retouch_ai","webimage-il-std-ph-YogaDont",False,AI),
("ai_office_do","retouch_ai","webimage-il-std-ph-OfficeDo",True,AI),("ai_office_dont","retouch_ai","webimage-il-std-ph-OfficeDont",False,AI),
]
