"""Surface regressions: endpoint identity, clipping, UV ownership and anatomy."""
from pathlib import Path
from dataclasses import replace
import math
import json
import tempfile
import unittest

from PySide6.QtCore import QRectF,Qt
from PySide6.QtGui import QColor,QImage,QPainter

from gpt_niang_linux.model.head import HeadFrame,ear_back_material
from gpt_niang_linux.model.motion import Animator
from gpt_niang_linux.model.render import DragonRenderer
from gpt_niang_linux.model.silhouette import draw_quad
from gpt_niang_linux.model.raster_mesh import draw_mesh
from test_model import synthetic_model


class HeadSurfaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();root=Path(cls.tmp.name);synthetic_model(root)
        cls.renderer=DragonRenderer(root);cls.head=cls.renderer.layered_head

    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()

    def test_direction_changes_draw_inbetweens_and_match_the_native_anchor(self):
        import numpy as np
        a=Animator()
        a.set_view('left')
        pose=a.pose()
        def frame(**fields):
            ink=self.renderer.render(replace(pose,**fields),192)
            return np.frombuffer(ink.constBits(),np.uint8).copy().astype(np.int16)
        native=frame()
        np.testing.assert_array_equal(native,frame(camera_angle=90))
        samples=[frame(blend_view='back-left',view_mix=t) for t in (.10,.30,.4999,.5001,.70,.90)]
        for x,y in zip(samples,samples[1:]):
            self.assertFalse(np.array_equal(x,y))
        self.assertLess(np.abs(samples[2]-samples[3]).mean(),np.abs(samples[0]-samples[-1]).mean()*.10)
        for t in (.1,.3,.7,.9):
            np.testing.assert_array_equal(frame(camera_angle=90+45*t),frame(blend_view='back-left',view_mix=t))

    def test_rear_and_profile_baked_necks_do_not_form_opaque_skin_blocks(self):
        for name in ('back-right','right','right247','right292'):
            frame=self.head.frame(name)
            image=frame.image.convertToFormat(QImage.Format.Format_RGBA8888)
            pixels=bytes(image.constBits());count=0
            for index in range(image.width()*image.height()):
                world_y=frame.box[1]+index//image.width()/image.height()*frame.box[3]
                if world_y<=468:continue
                r,g,b,a=pixels[index*4:index*4+4]
                if a>128 and r>=175 and g>=110 and b>=110 and r>=b+2 and r>=g+1:count+=1
            self.assertLess(count,64,name)

    def test_all_head_surface_endpoints_use_the_complete_native_material(self):
        for name,angle in self.head.choices.items():
            a,b,_=self.renderer._neighbors(angle,self.head.choices)
            first,second=self.head.frame(a),self.head.frame(b)
            for phase in (.05,.2,.4,.65,.85,.95):
                y=first.palette.ys[0]+(first.palette.ys[-1]-first.palette.ys[0])*phase
                row,_,source_y,_=self.head.sample_rows(first,second,0,y)
                self.assertEqual(row,self.head.common_row(first,second,0,y),name)
                self.assertAlmostEqual(source_y,y,msg=name)
                self.assertTrue(all(left<=right for left,right in zip(row,row[1:])),name)

    def test_lower_curl_boundary_moves_continuously_between_materials(self):
        for angle in self.head.choices.values():
            a,b,_=self.renderer._neighbors(angle,self.head.choices);a,b=self.head.frame(a),self.head.frame(b)
            for amount in (.49999,.5,.50001):
                bottom=a.palette.ys[-1]+(b.palette.ys[-1]-a.palette.ys[-1])*amount
                _,_,ay,by=self.head.sample_rows(a,b,amount,bottom)
                self.assertAlmostEqual(ay,a.palette.ys[-1]);self.assertAlmostEqual(by,b.palette.ys[-1])

    def test_covered_face_rows_do_not_jump_to_the_outer_head_edge(self):
        for angle,y in ((78.75,270),(123.75,287),(235,279)):
            a,b,t=self.renderer._neighbors(angle,self.head.choices);a,b=self.head.frame(a),self.head.frame(b)
            first=self.head.common_row(a,b,t,y);second=self.head.common_row(a,b,t,y+1)
            self.assertLess(max(abs(x-z) for x,z in zip(first,second)),30.,angle)

    def test_canonical_features_keep_the_source_texture_mirror(self):
        for name in ('right','right247','right292'):
            frame=self.head.frame(name)
            self.assertTrue(frame.face['flip'])
            for key,spec in frame.feature_specs.items():
                original=frame.face['features'][key]
                self.assertEqual(spec['flipX'],bool(original.get('flipX'))^True)

    def test_expression_decorations_remain_on_visible_anatomical_cheeks(self):
        front=self.head.frame('front');layout=self.head._layout(front,front,0)
        self.assertTrue(all(rect[0]>0 and rect[2]>0 for rect in layout['blush']))
        self.assertTrue(all(point[0]>0 and point[1]>0 for point in layout['tears']))
        profile=self.head.frame('left');layout=self.head._layout(profile,profile,0)
        self.assertEqual(layout['eyeOpacity'],[0.,1.]);self.assertEqual(layout['winkEye'],1)

    def test_back_ear_material_has_the_exact_same_alpha_and_root_coordinates(self):
        for name in ('earLeft','earRight'):
            front=self.head.parts[name];back=self.head.parts[name+'Back']
            self.assertEqual(front[1:],back[1:]);self.assertEqual(front[0].size(),back[0].size())
            a=front[0].convertToFormat(QImage.Format.Format_RGBA8888)
            b=back[0].convertToFormat(QImage.Format.Format_RGBA8888)
            self.assertEqual(bytes(a.constBits())[3::4],bytes(b.constBits())[3::4])
            rgba=bytes(b.constBits())
            self.assertFalse(any(rgba[i+3]>128 and max(rgba[i:i+3])<32 for i in range(0,len(rgba),4)))

    def test_tail_bend_keeps_adjacent_opaque_pixels_together(self):
        a=Animator();a.set_view('back');a.play('land');a.advance(.325);pose=a.pose()
        rest,posed=self.renderer._tail_geometry(pose);mapping=self.renderer._tail_mapping(pose,rest,posed)
        spec=self.renderer.puppet['tailViews']['back']
        x,y,w,h=spec['box']
        pixel_width=w/self.renderer.puppet_images['tail@back'].width()
        for joint in ('midUV','lowUV','thinUV','leafBaseUV'):
            u,v=spec[joint];p=(x+u*w,y+v*h)
            self.assertLess(math.dist(mapping(p),mapping((p[0]+pixel_width,p[1]))),2*pixel_width)

    def test_tail_crossing_uses_one_material_at_a_given_heading(self):
        a=Animator();a.set_view('back');pose=a.pose()
        def render_tail(view, heading):
            im=QImage(400,250,QImage.Format.Format_ARGB32_Premultiplied)
            im.fill(Qt.GlobalColor.transparent)
            painter=QPainter(im);painter.scale(.65,.65);painter.translate(-100,-615)
            self.renderer._render_tail(painter,replace(pose,view=view,tail_heading=heading))
            painter.end()
            return im
        for heading,first,second in ((202.5,'back','back-right'),(337.5,'front-right','front')):
            first=render_tail(first,heading);second=render_tail(second,heading)
            pixels=bytes(first.constBits());other=bytes(second.constBits())
            self.assertGreater(sum(alpha>128 for alpha in pixels[3::4]),1000)
            self.assertLess(sum(abs(a-b)>32 for a,b in zip(pixels,other)),len(pixels)*.001)

    def test_end_on_leaf_matches_native_paint_with_both_triangle_windings(self):
        import numpy as np
        root = self.renderer.extension_directory
        tail = self.renderer.turning_tail
        spec = json.loads((root / 'turn-tail.json').read_text())['end']
        x, y, w, h = spec['box']
        width, height = round(2*w), round(2*h)

        def leaf(mirrored, projected):
            image = QImage(width,height,QImage.Format.Format_ARGB32_Premultiplied)
            image.fill(Qt.GlobalColor.transparent)
            painter = QPainter(image)
            painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
            left = 850-x-w if mirrored else x
            painter.scale(width/w,height/h)
            painter.translate(-left,-y)
            if projected:
                surface = tail.surfaces[mirrored]
                tail.draw(painter,(surface,surface,0),surface[0],self.renderer._mix)
            else:
                source = QImage(str(root / spec['source']))
                if mirrored:
                    source = source.flipped(Qt.Orientation.Horizontal)
                painter.drawImage(QRectF(left,y,w,h),source)
            painter.end()
            alpha = np.frombuffer(image.constBits(),np.uint8).reshape(height,width,4)[:,:,3]
            if mirrored:
                alpha = alpha[:,::-1]
            return alpha[round(.49*height):round(.89*height),:round(.42*width)] >= 128

        for mirrored in (False,True):
            actual, reference = leaf(mirrored,True), leaf(mirrored,False)
            self.assertGreater((actual & reference).sum()/(actual | reference).sum(),.97,mirrored)

    def test_profile_mouth_centres_are_inside_the_visible_skin(self):
        for name in ('left67','left','left112','right247','right','right292'):
            frame=self.head.frame(name)
            x,y,w,h=frame.features['mouth'];bx,by,bw,bh=frame.box
            mask=frame.skin_mask
            for offset in (-3,0,3):
                px=int((x+w/2+offset-bx)/bw*mask.width())
                py=int((y+h/2-by)/bh*mask.height())
                self.assertGreater(mask.pixelColor(px,py).alpha(),128,name)


class RasterSafetyTests(unittest.TestCase):
    def test_far_arm_emerges_from_behind_hair_with_an_opaque_depth_edge(self):
        import numpy as np
        from gpt_niang_linux.model.turn_surface import PaintStack, TurnSurfaces, blank
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / 'fields.npz'
            np.savez(archive)
            renderer = TurnSurfaces(archive)
        stacks = []
        for order in (('garment','hairBack'),('hairBack','garment')):
            stack = PaintStack(100)
            for group in order:
                paint = QColor('red' if group == 'garment' else 'blue')
                stack.begin(group).fillRect(128,128,768,768,paint)
            stack.finish_layer()
            stacks.append(stack)
        image = blank(100)
        painter = QPainter(image)
        painter.scale(100/1024,100/1024)
        renderer.draw(painter,'body.test',*stacks,.5)
        painter.end()
        self.assertEqual({image.pixelColor(x,50).name() for x in (25,75)}, {'#ff0000','#0000ff'})

    def test_back_hair_does_not_copy_an_incoming_lock_outside_the_crown(self):
        import numpy as np
        from gpt_niang_linux.model.turn_surface import transfer_paint
        crown = np.zeros((64,64,4),np.uint8)
        crown[18:58,18:46] = 255
        locks = crown.copy()
        locks[8:14,4:18] = 255
        rendered = transfer_paint(crown,locks,.05,'hairBack')
        self.assertEqual(rendered[9:13,5:14,3].max(),0)
        self.assertEqual(rendered[30,30,3],255)

    def test_neck_cleanup_preserves_small_warm_hair_pixels_even_inside_the_roi(self):
        frame=HeadFrame.__new__(HeadFrame)
        frame.image=QImage(210,210,QImage.Format.Format_ARGB32_Premultiplied);frame.image.fill(QColor('white'))
        painter=QPainter(frame.image);painter.fillRect(80,150,30,30,QColor('#f4d6c5'));painter.end()
        frame.image.setPixelColor(90,145,QColor('#f4d6c5'))
        frame.box=[320.,300.,210.,210.];frame.face=None;frame.neck_regions=[[395,440,40,50]]
        frame._skin_rows()
        self.assertEqual(frame.image.pixelColor(95,165).alpha(),0)
        self.assertEqual(frame.image.pixelColor(90,145).alpha(),255)
        self.assertEqual(frame.image.pixelColor(160,170).alpha(),255)

    def test_airborne_replays_and_new_jumps_preserve_the_current_flight(self):
        for action in ('jump','hop','toss','flap'):
            a=Animator();a.set_view('front');a.play('jump')
            for _ in range(63):a.advance(.01)
            before=a.pose();a.play(action);after=a.pose()
            self.assertTrue(after.airborne,action);self.assertAlmostEqual(after.root_y,before.root_y)
            self.assertAlmostEqual(after.vertical_velocity,before.vertical_velocity)
            self.assertIsNotNone(a.fall);self.assertEqual(a.after_land,action)

    def test_throw_releases_from_the_current_grab_height(self):
        a=Animator();a.set_view('front');a.play('carried')
        for _ in range(50):a.advance(.01)
        height=a.pose().root_y;a.play('toss')
        self.assertAlmostEqual(a.pose().root_y,height);self.assertTrue(a.pose().airborne)
        self.assertLess(a.pose().vertical_velocity,-400)
        for _ in range(20):self.assertLess(a.advance(.01).root_y,height)
        self.assertFalse(a.after_land)
    def test_mesh_composite_keeps_its_world_position_after_local_source_sampling(self):
        source=QImage(16,16,QImage.Format.Format_ARGB32_Premultiplied);source.fill(QColor('white'))
        output=QImage(600,600,QImage.Format.Format_ARGB32_Premultiplied);output.fill(Qt.GlobalColor.transparent)
        painter=QPainter(output);draw_mesh(painter,source,[300,400,48,100],lambda p:(p[0]+20,p[1]+10),columns=3,rows=8);painter.end()
        rgba=output.convertToFormat(QImage.Format.Format_RGBA8888);alpha=bytes(rgba.constBits())[3::4]
        points=[(i%600,i//600) for i,a in enumerate(alpha) if a>128]
        self.assertLess(abs(min(x for x,y in points)-320),2);self.assertLess(abs(min(y for x,y in points)-410),2)
        self.assertLess(abs(max(x for x,y in points)-367),2);self.assertLess(abs(max(y for x,y in points)-509),2)

    def test_closing_quad_cannot_paint_a_wedge_outside_its_target(self):
        source=QImage(16,16,QImage.Format.Format_ARGB32_Premultiplied);source.fill(QColor('white'))
        output=QImage(128,128,QImage.Format.Format_ARGB32_Premultiplied);output.fill(Qt.GlobalColor.transparent)
        painter=QPainter(output)
        draw_quad(painter,source,[(0,0),(1e-9,0),(16,16),(0,16)],[(40,40),(40.0001,40),(60,80),(40,80)])
        painter.end();rgba=output.convertToFormat(QImage.Format.Format_RGBA8888);alpha=bytes(rgba.constBits())[3::4]
        self.assertGreater(max(alpha),0)
        self.assertFalse(any(a for i,a in enumerate(alpha) if i%128<38 or i%128>62 or i//128<38 or i//128>82))

    def test_late_run_cancel_settles_limbs_without_a_one_millisecond_reset(self):
        a=Animator();a.set_view('left');a.play('run')
        for _ in range(1000):
            if a.elapsed>=7.499/2.1:break
            a.advance(min(.01,7.499/2.1-a.elapsed))
        previous=a.pose();a.cancel()
        for _ in range(5):
            current=a.advance(.001)
            for node in previous.legs:
                self.assertLess(math.dist((previous.legs[node]['x'],previous.legs[node]['y']),(current.legs[node]['x'],current.legs[node]['y'])),3.)
            previous=current


if __name__=='__main__':unittest.main()
